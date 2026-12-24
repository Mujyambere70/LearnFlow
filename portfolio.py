from io import BytesIO
from pathlib import Path
import re
import textwrap
import arabic_reshaper
from bidi import get_display
import segno
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from db import Missing, Invalid, key
from paths import student
from core_store import field


class PortfolioMixin:
    def save_portfolio(self, uid, d):
        with self.tx(True) as t:
            student(t, uid)
            action = d.get("action")
            if action == "save":
                t.run(
                    """INSERT INTO portfolios VALUES(?,?,?,?,NULL) ON CONFLICT(uid) DO UPDATE SET
                    headline=excluded.headline,projects=excluded.projects,languages=excluded.languages,public_id=NULL""",
                    (
                        uid,
                        field(d, "headline", 130),
                        field(d, "projects", 4000, True),
                        field(d, "languages", 500, True),
                    ),
                )
            elif action in ("publish", "revoke"):
                if not t.run(
                    "UPDATE portfolios SET public_id=? WHERE uid=?",
                    (key() if action == "publish" else None, uid),
                ).rowcount:
                    raise Invalid()
            else:
                raise Invalid()
            t.log(uid, "portfolio " + action)

    def portfolio(self, uid=None, code=None):
        with self.tx() as t:
            row = t.one(
                """SELECT u.name,u.id,p.headline,p.projects,p.languages,p.public_id FROM users u
              LEFT JOIN portfolios p ON p.uid=u.id WHERE u.active=1 AND u.role='student' AND
              ((u.id=? AND ?='') OR (p.public_id=? AND ?<>''))""",
                (uid, code or "", code or "", code or ""),
            )
            if not row:
                raise Missing()
            owner = row.pop("id")
            row["courses"] = t.all(
                "SELECT id,title FROM certificates WHERE uid=? ORDER BY issued DESC",
                (owner,),
            )
            row["tracks"] = t.all(
                "SELECT id,title FROM track_certs WHERE uid=? ORDER BY issued DESC",
                (owner,),
            )
            row["solved"] = [
                r["event"][6:]
                for r in t.all(
                    "SELECT event FROM rewards WHERE uid=? AND event LIKE 'solve:%' ORDER BY event",
                    (owner,),
                )
            ]
            return row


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
        if data[k]:
            line(title, 14, True)
            line(data[k])
    for k, title, prefix in [
        ("courses", "Recorded course completion", "/verify/"),
        ("tracks", "Tracks · includes browser practice", "/verify/track/"),
    ]:
        if data[k]:
            line(title, 14, True)
        for cert in data[k]:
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
    line("Python · browser-reported practice only", 14, True)
    line(", ".join(data["solved"]) or "No recorded solves.")
    doc.save()
    return out.getvalue()
