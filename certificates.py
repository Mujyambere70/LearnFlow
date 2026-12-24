from io import BytesIO
from pathlib import Path
import segno
import arabic_reshaper
import re
from bidi import get_display
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from world import date


def pdf(cert, url, brand):
    font = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
    face = "Helvetica"
    if Path(font).exists():
        face = "DejaVu"
        pdfmetrics.registerFont(TTFont(face, font))
    out = BytesIO()
    doc = Canvas(out, pagesize=(840, 594))
    doc.setFillColor("#f6f7ed")
    doc.rect(0, 0, 840, 594, fill=1, stroke=0)
    doc.setStrokeColor("#166454")
    doc.setLineWidth(4)
    doc.rect(22, 22, 796, 550)
    doc.setFillColor("#133d36")
    for text, y, sz in [
        (brand, 491, 24),
        (
            (
                "TRACK COMPLETION CERTIFICATE"
                if "evidence" in cert
                else "CERTIFICATE OF COMPLETION"
            ),
            425,
            31,
        ),
        (cert["learner"], 337, 38),
        ("completed", 283, 15),
        (cert["title"], 235, 26),
        (date(cert["issued"], "en"), 181, 15),
        (
            (
                "Verified course records · Coding practice is browser-reported"
                if "evidence" in cert
                else "Course record only · Python practice is browser-reported"
            ),
            145,
            12,
        ),
        (cert["id"], 97, 11),
    ]:
        use_face = face
        if re.search(r"[一-鿿]", text):
            use_face = "STSong-Light"
            pdfmetrics.registerFont(UnicodeCIDFont(use_face))
        elif re.search(r"[؀-ۿ]", text):
            text = get_display(arabic_reshaper.reshape(text))
        doc.setFont(
            use_face, min(sz, 705 / max(pdfmetrics.stringWidth(text, use_face, 1), 1))
        )
        doc.drawCentredString(420, y, text)
    qr = BytesIO()
    segno.make(url, micro=False).save(qr, kind="png", scale=6)
    doc.drawImage(ImageReader(qr), 675, 50, 118, 118)
    doc.linkURL(url, (675, 50, 793, 168))
    doc.showPage()
    doc.save()
    return out.getvalue()
