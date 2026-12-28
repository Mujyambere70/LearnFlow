"""Private lesson media. Captions share the lesson's access and backup lifecycle."""
from base64 import b64decode, b64encode
from html import escape
import re

from db import Invalid
from i18n import LANGS

TIMED = re.compile(r"(\d{1,5}(?:\.\d{1,3})?) +(\d{1,5}(?:\.\d{1,3})?) +(.+)")


def check_mp4(data):
    """Require complete MP4 boxes, movie metadata and nonempty media data."""
    offset = 0
    movie = payload = False
    for _ in range(10000):
        if offset == len(data):
            if movie and payload:
                return
            break
        if offset + 8 > len(data):
            break
        size = int.from_bytes(data[offset:offset+4], "big")
        kind = data[offset+4:offset+8]
        header = 8
        if size == 1:
            header = 16
            size = int.from_bytes(data[offset+8:offset+16], "big")
        elif size == 0:
            size = len(data) - offset
        if size < header or offset + size > len(data):
            break
        if kind == b"moov":
            metadata = data[offset+header:offset+size]
            movie = b"mvhd" in metadata and b"trak" in metadata and b"vide" in metadata
        if kind == b"mdat" and size > header:
            payload = True
        offset += size
    raise Invalid()


def clock(ms):
    minutes, ms = divmod(ms, 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{ms // 1000:02}.{ms % 1000:03}"


def parse(text):
    cues, lines = [], []
    previous = 0
    for line in text.splitlines():
        if not line.strip():
            continue
        match = TIMED.fullmatch(line.strip())
        if match:
            start, end = [round(float(v) * 1000) for v in match.group(1, 2)]
            if not previous <= start < end <= 86400000:
                raise Invalid()
            previous = end
            line = match[3]
            cues.append(f"{clock(start)} --> {clock(end)}\n{escape(line, quote=False)}")
        lines.append(line)
    if cues and len(cues) != len(lines):
        raise Invalid()
    return "\n".join(lines), "WEBVTT\n\n" + "\n\n".join(cues) + "\n" if cues else ""


def decode(content):
    lang, text = b64decode(content).decode().split("\n", 1)
    return lang, text


def save_media(t, lid, data, media, source):
    video = media.get("video")
    remove = data.get("remove_video")
    if (video and (source or remove)) or (media.get("attachment") and data.get("remove_attachment")):
        raise Invalid()
    if remove:
        t.run("DELETE FROM files WHERE lid=? AND kind='video'", (lid,))
    if data.get("remove_attachment"):
        t.run("DELETE FROM files WHERE lid=? AND kind='attachment'", (lid,))
    if video or remove or "transcript" in data:
        t.run("DELETE FROM files WHERE lid=? AND kind='transcript'", (lid,))
    text = data.get("transcript", "").strip()
    if text and not remove:
        if not video and not t.one("SELECT 1 FROM files WHERE lid=? AND kind='video'", (lid,)):
            raise Invalid()
        lang = data.get("speech_language")
        if lang not in LANGS or len(text) > 60000 or "\x00" in text:
            raise Invalid()
        parse(text)
        media["transcript"] = ("text/plain", b64encode((lang+"\n"+text).encode()).decode())
    for kind, item in media.items():
        if item:
            t.run(
                "INSERT INTO files VALUES(?,?,?,?) ON CONFLICT(lid,kind) DO UPDATE SET mime=excluded.mime,content=excluded.content",
                (lid, kind, *item),
            )
