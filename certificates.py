"""Vector course and track certificates. The linked record is authoritative."""
from io import BytesIO
from pathlib import Path
import math
import re
import arabic_reshaper
import segno
from bidi import get_display
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen.canvas import Canvas
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from world import date

INK = "#112f37"
TEAL = "#08564e"
GOLD = "#b48738"
PAPER = "#fffdf5"


def polygon(c, points, fill):
    p = c.beginPath()
    p.moveTo(*points[0])
    for xy in points[1:]:
        p.lineTo(*xy)
    p.close()
    c.setFillColor(fill)
    c.drawPath(p, fill=1, stroke=0)


def book(c, x, y, scale):
    c.saveState()
    c.translate(x, y)
    c.scale(scale, scale)
    c.setFillColor(TEAL)
    c.roundRect(-18, -18, 36, 36, 10, fill=1, stroke=0)
    for sign, color in [(1, "#ffb448"), (-1, PAPER)]:
        c.saveState()
        c.scale(sign, 1)
        p = c.beginPath()
        p.moveTo(1, -8)
        p.curveTo(4, -6, 7, -5, 12, -5)
        p.lineTo(12, 9)
        p.curveTo(7, 9, 4, 8, 1, 6)
        p.close()
        c.setFillColor(color)
        c.drawPath(p, stroke=0, fill=1)
        c.restoreState()
    c.restoreState()


def seal(c):
    c.saveState()
    c.translate(420, 136)
    for sign in (-1, 1):
        c.saveState()
        c.scale(sign, 1)
        polygon(c, [(2,-30),(25,-26),(44,-68),(27,-62),(18,-77)], TEAL)
        c.setStrokeColor("#ddbc74")
        c.setLineWidth(1)
        c.line(24,-32,37,-62)
        c.restoreState()
    edge = []
    for i in range(144):
        angle = math.pi*i/72
        r = 51 if i % 2 else 55
        edge.append((r*math.cos(angle),r*math.sin(angle)))
    polygon(c, edge, GOLD)
    for r, color in [(50,"#f8e3a9"),(48,GOLD),(46,INK),(32,"#eed28b"),(30,TEAL),(28,PAPER)]:
        c.setFillColor(color)
        c.circle(0,0,r,fill=1,stroke=0)
    c.setFont("Helvetica-Bold",8)
    c.setFillColor("#ffeba9")
    for word, direction in [("LEARNFLOW",1),("OFFICIAL SEAL",-1)]:
        for i, char in enumerate(word):
            c.saveState()
            c.rotate((len(word)/2-.5-i)*direction*10)
            c.drawCentredString(0,39*direction-3,char)
            c.restoreState()
    for x in (-39,39):
        c.circle(x,0,1.8,stroke=0,fill=1)
    book(c,0,0,1.05)
    c.restoreState()


def signature(c):
    # Original cursive LF monogram for the issuer, never a person's signature.
    c.saveState()
    c.translate(584,126)
    c.setStrokeColor(INK)
    c.setLineCap(1)
    c.setLineWidth(1.7)
    for points in [
        [(0,13),(15,5,57,38,47,44),(33,51,28,-5,9,-2),(-5,1,16,12,35,3),
         (50,-4,60,-2,67,5)],
        [(47,29),(64,44,86,32,115,43)],
        [(82,37),(72,32,65,-10,52,-12),(41,-14,56,8,90,17)],
        [(60,14),(70,13,87,20,99,19)],
        [(26,-12),(62,-3,112,4,144,2)],
    ]:
        p = c.beginPath()
        p.moveTo(*points[0])
        for curve in points[1:]:
            p.curveTo(*curve)
        c.drawPath(p)
    c.restoreState()


def pdf(cert, url, brand, *, sample=False):
    for font in ("DejaVuSans", "DejaVuSerif"):
        path = Path("/usr/share/fonts/truetype/dejavu") / (font+".ttf")
        if path.exists() and font not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(font, str(path)))
    out = BytesIO()
    c = Canvas(out, pagesize=(840,594))
    c.setTitle(("Sample | " if sample else "") + brand + " | " + cert["title"])
    c.setAuthor(brand)

    def label(text, x, y, size, face="Helvetica", color=INK, width=650, left=False):
        if re.search(r"[一-鿿]",text):
            face = "STSong-Light"
            pdfmetrics.registerFont(UnicodeCIDFont(face))
        elif not text.isascii():
            arabic = bool(re.search(r"[؀-ۿ]",text))
            if arabic:
                text = get_display(arabic_reshaper.reshape(text))
            alt = "DejaVuSerif" if face.startswith("Times") and not arabic else "DejaVuSans"
            if alt in pdfmetrics.getRegisteredFontNames():
                face = alt
        c.setFont(face, min(size,width/max(pdfmetrics.stringWidth(text,face,1),1)))
        c.setFillColor(color)
        (c.drawString if left else c.drawCentredString)(x,y,text)

    c.setFillColor(PAPER)
    c.rect(0,0,840,594,fill=1,stroke=0)
    for x,y,sx,sy in [(0,0,1,1),(840,0,-1,1),(0,594,1,-1),(840,594,-1,-1)]:
        c.saveState()
        c.translate(x,y)
        c.scale(sx,sy)
        polygon(c, [(0,0),(175,0),(0,128)], GOLD)
        polygon(c, [(0,0),(163,0),(0,119)], TEAL)
        polygon(c, [(0,0),(125,0),(0,103)], INK)
        c.setStrokeColor("#daba72")
        c.setLineWidth(.38)
        for i in range(1,23):
            c.line(i*6,0,0,(23-i)*4.6)
        c.restoreState()
    for inset, weight in [(18,1.3),(23,.45)]:
        c.setLineWidth(weight)
        c.setStrokeColor("#cba65d")
        c.rect(inset,inset,840-inset*2,594-inset*2)
    w = min(210,pdfmetrics.stringWidth(brand,"Helvetica-Bold",21))
    book(c,420-w/2-6,526,.94)
    label(brand,441,519,21,"Helvetica-Bold",TEAL,210)
    if sample:
        label("S A M P L E",698,524,10,"Helvetica-Bold",TEAL)
    label("Certificate of Completion",420,444,49,"Times-Roman")
    c.setStrokeColor(GOLD)
    c.setLineWidth(.7)
    for x in (296,436):
        c.line(x,421,x+108,421)
    polygon(c,[(411,421),(420,425),(429,421),(420,417)],GOLD)
    label("THIS CERTIFIES THAT",420,388,10,"Helvetica-Bold",TEAL)
    label(cert["learner"],420,330,43,"Times-Italic",INK,672)
    c.setStrokeColor("#d9c9a5")
    c.line(169,313,671,313)
    track = "evidence" in cert
    label("has successfully completed the learning track" if track else
          "has successfully completed the course",420,287,14,"Times-Roman")
    label(cert["title"],420,244,26,"Helvetica-Bold",TEAL,677)
    label("Issued on " + date(cert["issued"],"en"),420,215,12)
    seal(c)
    signature(c)
    c.setStrokeColor(GOLD)
    c.line(562,106,732,106)
    label(brand,647,89,11,"Helvetica-Bold",TEAL,179)
    label("Issuer signature",647,74,9)
    qr = segno.make(url,micro=False,error="m")
    matrix = list(qr.matrix_iter(border=4))
    step = 89/len(matrix)
    c.setFillColor(INK)
    for i,line in enumerate(matrix):
        for j,bit in enumerate(line):
            if bit:
                c.rect(91+j*step,174-(i+1)*step,step+.03,step+.03,stroke=0,fill=1)
    c.linkURL(url,(91,85,180,174))
    label("View course" if sample else "Verify online",135.5,75,9,"Helvetica-Bold",TEAL)
    label("SAMPLE" if sample else "CREDENTIAL ID",190,139,9,"Helvetica-Bold",TEAL,152,True)
    label("No credential issued" if sample else cert["id"],190,120,10,"Helvetica",INK,153,True)
    label("Scan to preview the course" if sample else "Scan to check this record",190,103,9,"Helvetica",INK,153,True)
    label(("Verified course records" if track else "Course record only") +
          "  |  Python practice is browser-reported",420,39,9,"Helvetica",TEAL)
    c.showPage()
    c.save()
    return out.getvalue()
