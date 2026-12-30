from io import BytesIO
from pathlib import Path
import re
import json
import hashlib
import textwrap
import arabic_reshaper
from bidi import get_display
import segno
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from db import Missing, Invalid, key, now
from paths import student
from core_store import field


SECTIONS = ("projects", "languages", "courses", "tracks", "solved")


class PortfolioConflict(Invalid):
    pass


def selection(data, form):
    if form.get("days") not in ("7", "30", "90"):
        raise Invalid()
    chosen = form.getlist("section")
    if not set(chosen) <= set(SECTIONS):
        raise Invalid()
    return {k: data[k] for k in ("name", "headline", *chosen)}


def personal(t, uid):
    row = t.one(
        """SELECT u.name,p.headline,p.projects,p.languages,p.public_id,
                  l.code,l.expires FROM users u
           LEFT JOIN portfolios p ON p.uid=u.id LEFT JOIN portfolio_links l ON l.uid=p.uid
           WHERE u.id=? AND u.active=1 AND u.role='student'""", (uid,))
    if not row:
        raise Missing()
    link = row.pop("code")
    if link and row["expires"] > now():
        row["public_id"] = link
    row["courses"] = t.all(
        "SELECT id,title FROM certificates WHERE uid=? ORDER BY issued DESC,id", (uid,))
    row["tracks"] = t.all(
        "SELECT id,title FROM track_certs WHERE uid=? ORDER BY issued DESC,id", (uid,))
    row["solved"] = [r["event"][6:] for r in t.all(
        "SELECT event FROM rewards WHERE uid=? AND event LIKE 'solve:%' ORDER BY event", (uid,))]
    # Bind the preview to saved content, awards, account and current sharing state.
    row["version"] = hashlib.sha256(json.dumps([uid,row],sort_keys=True).encode()).hexdigest()
    return row


class PortfolioMixin:
    def save_portfolio(self, uid, d):
        with self.tx(True) as t:
            student(t, uid)
            action = d.get("action")
            if "version" in d or action in ("share", "preview", "selected_pdf", "publish"):
                data = personal(t, uid)
                # A pre-upgrade form must not replace a newer selective link.
                if action == "publish" and (data["public_id"] or data["expires"] is not None):
                    raise PortfolioConflict()
                if (action != "publish" or "version" in d) and d.get("version") != data["version"]:
                    raise PortfolioConflict()
            if action in ("share", "preview", "selected_pdf", "publish"):
                if not data["headline"]:
                    raise Invalid()
                if action == "publish":
                    # Pre-upgrade forms explicitly offered the entire portfolio.
                    snapshot = {k: data[k] for k in ("name","headline",*SECTIONS)}
                    days = 30
                else:
                    if d.get("keep_link") and (not data["public_id"] or data["expires"] is not None):
                        raise PortfolioConflict()
                    snapshot = selection(data, d)
                    days = int(d["days"])
                if action in ("preview", "selected_pdf"):
                    return snapshot
                # Existing recipients keep access only when the learner chooses this explicitly.
                keep = action == "share" and d.get("keep_link") == "1"
                code = data["public_id"] if keep else key()
                t.run("UPDATE portfolios SET public_id=NULL WHERE uid=?", (uid,))
                t.run("""INSERT INTO portfolio_links(uid,code,expires,snapshot) VALUES(?,?,?,?)
                      ON CONFLICT(uid) DO UPDATE SET code=excluded.code,expires=excluded.expires,
                      snapshot=excluded.snapshot""",
                      (uid, code, now()+days*86400, json.dumps(snapshot,ensure_ascii=False)))
            elif action == "save":
                t.run(
                    """INSERT INTO portfolios VALUES(?,?,?,?,NULL) ON CONFLICT(uid) DO UPDATE SET
                    headline=excluded.headline,projects=excluded.projects,languages=excluded.languages,public_id=NULL""",
                    (uid, field(d, "headline", 130), field(d, "projects", 4000, True),
                     field(d, "languages", 500, True)))
            elif action == "revoke":
                if not t.run("UPDATE portfolios SET public_id=NULL WHERE uid=?", (uid,)).rowcount:
                    raise Invalid()
            else:
                raise Invalid()
            if action not in ("share", "publish"):
                t.run("DELETE FROM portfolio_links WHERE uid=?", (uid,))
            t.log(uid, "portfolio " + action)

    def portfolio(self, uid=None, code=None):
        with self.tx() as t:
            if code is None:
                return personal(t, uid)
            if not re.fullmatch("[0-9a-f]{32}", code):
                raise Missing()
            link = t.one("""SELECT l.snapshot FROM portfolio_links l JOIN users u ON u.id=l.uid
                           WHERE l.code=? AND l.expires>? AND u.active=1 AND u.role='student'""",
                         (code,now()))
            if link:
                return json.loads(link["snapshot"])
            # Preserve existing links until replaced, edited or revoked.
            legacy = t.one("SELECT uid FROM portfolios WHERE public_id=?", (code,))
            if not legacy:
                raise Missing()
            row = personal(t, legacy["uid"])
            if row["public_id"] != code:
                raise Missing()
            return {k: row[k] for k in ("name","headline",*SECTIONS)}


def resume(data, origin):
    out = BytesIO()
    doc = Canvas(out, pagesize=(595, 842))
    font = "Helvetica"
    path = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    if Path(path).exists():
        font = "LFResume"
        pdfmetrics.registerFont(TTFont(font, path))
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    y = 790

    def space(h):
        nonlocal y
        if y - h < 45:
            doc.showPage()
            y = 790

    def line(text, size=11, heading=False, width=490):
        nonlocal y
        if not text:
            return
        for paragraph in text.splitlines():
            for value in textwrap.wrap(paragraph, max(12, int(width / (size * 0.62)))):
                space(size + 9)
                face = "STSong-Light" if re.search("[一-鿿]", value) else font
                if re.search("[؀-ۿ]", value):
                    value = get_display(arabic_reshaper.reshape(value))
                doc.setFillColor("#126552" if heading else "#172e2b")
                doc.setFont(
                    face,
                    min(size, width / max(1, pdfmetrics.stringWidth(value, face, 1))),
                )
                doc.drawString(48, y, value)
                y -= size + 7

    line(data["name"], 24, True)
    line(data["headline"], 14)
    for title, k in [
        ("Projects · self-reported", "projects"),
        ("Language scores · self-reported", "languages"),
    ]:
        if data.get(k):
            line(title, 14, True)
            line(data[k])
    for k, title, prefix in [
        ("courses", "Recorded course completion", "/verify/"),
        ("tracks", "Tracks · includes browser practice", "/verify/track/"),
    ]:
        if data.get(k):
            line(title, 14, True)
        for cert in data.get(k, ()):
            space(110)
            url = origin.rstrip("/") + prefix + cert["id"]
            png = BytesIO()
            segno.make(url, micro=False).save(png, kind="png", scale=5)
            doc.drawImage(ImageReader(png), 472, y - 62, 74, 74)
            doc.linkURL(url, (472, y - 62, 546, y + 12))
            start = y
            line(cert["title"], 12, width=405)
            line("Scan or select the QR code to verify the record.", 9, width=405)
            y = min(y - 8, start - 83)
    if "solved" in data:
        line("Python · browser-reported practice only", 14, True)
        line(", ".join(data["solved"]) or "No recorded solves.")
    doc.save()
    return out.getvalue()
