"""Private lesson media. Captions share the lesson's access and backup lifecycle."""
from base64 import b64decode, b64encode
from html import escape
import re

from db import Invalid, Missing, key
from i18n import LANGS

TIMED = re.compile(r"(\d{1,5}(?:\.\d{1,3})?) +(\d{1,5}(?:\.\d{1,3})?) +(.+)")


VIDEO_LIMIT = 64_000_000
BLOCK = 1024 * 1024


def check_mp4(stream):
    """Inspect boxes on the spooled upload without buffering the movie."""
    size = stream.seek(0, 2)
    if not 12 <= size <= VIDEO_LIMIT:
        raise Invalid()
    offset = 0
    movie = payload = False
    for _ in range(10000):
        if offset == size:
            if movie and payload:
                stream.seek(0)
                return size
            break
        stream.seek(offset)
        head = stream.read(8)
        if len(head) < 8:
            break
        length = int.from_bytes(head[:4], "big")
        kind = head[4:]
        if length == 1:
            length = int.from_bytes(stream.read(8), "big")
        elif length == 0:
            length = size - offset
        remaining = offset + length - stream.tell()
        if remaining < 0 or offset + length > size:
            break
        if not offset:
            if kind != b"ftyp" or remaining < 4 or stream.read(4) not in (
                b"isom", b"iso2", b"mp41", b"mp42", b"avc1", b"M4V "
            ):
                break
        if kind == b"moov":
            metadata = stream.read(min(remaining, 4 * BLOCK))
            movie = all(marker in metadata for marker in (b"mvhd", b"trak", b"vide"))
        if kind == b"mdat" and remaining:
            payload = True
        offset += length
    raise Invalid()


def store_video(t, lid, size, stream):
    version = key()
    t.run("INSERT INTO files VALUES(?, 'video', 'video/mp4', ?)",
          (lid, f"blocks:{version}:{size}"))
    for offset in range(0, size, BLOCK):
        chunk = stream.read(BLOCK)
        if len(chunk) != min(BLOCK, size-offset):
            raise Invalid()
        t.run("INSERT INTO files VALUES(?, ?, 'video/mp4', ?)",
              (lid, f"part:{version}:{offset//BLOCK}", b64encode(chunk).decode()))


def read_video(store, lid, version, start, stop):
    # Release the DB connection before yielding bytes to a slow client.
    # A replaced video cannot supply parts to an older response.
    end = (stop + BLOCK - 1) // BLOCK
    for first in range(start // BLOCK, end, 4):
        keys = [f"part:{version}:{i}" for i in range(first, min(first + 4, end))]
        with store.tx() as t:
            rows = t.all("SELECT kind, content FROM files WHERE lid=? AND kind IN (?,?,?,?)",
                         (lid, *keys, *([""] * (4 - len(keys)))))
        parts = {r["kind"]: r["content"] for r in rows}
        for index, name in enumerate(keys, first):
            if name not in parts:
                raise Missing()
            offset = index * BLOCK
            yield b64decode(parts[name])[max(start-offset, 0):stop-offset]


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
    video = media.pop("video", None)
    remove = data.get("remove_video")
    if (video and (source or remove)) or (media.get("attachment") and data.get("remove_attachment")):
        raise Invalid()
    if video or remove:
        t.run("DELETE FROM files WHERE lid=? AND (kind='video' OR kind LIKE 'part:%')", (lid,))
    if video:
        store_video(t, lid, *video)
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
