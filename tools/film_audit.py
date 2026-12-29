"""Inspect the actual media in each image, including a separate Fly rebuild."""

from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from python_track import CLIP_NAMES
from tools.python_films import seconds


def timeline(text, duration):
    lines = text.splitlines()
    if not lines or lines[0] != "WEBVTT":
        raise ValueError("Missing WebVTT header")
    previous = count = 0
    for i, line in enumerate(lines):
        if "-->" not in line:
            continue
        start, end = map(seconds, line.split(" --> "))
        if not previous <= start < end <= duration + .2 or i+1 == len(lines) or not lines[i+1].strip():
            raise ValueError("Invalid caption at " + line)
        previous = end
        count += 1
    if not count or duration - previous > 1:
        raise ValueError("Incomplete captions")
    return count


def inspect_clip(path):
    captions = path.with_suffix(".vtt")
    meta = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                    "stream=codec_name,duration", "-of", "json", str(path)])
    video, audio = json.loads(meta)["streams"]
    duration = float(video["duration"])
    # Four frames per second gives a one-frame tolerance of 250 ms.
    if (video["codec_name"] != "h264" or audio["codec_name"] != "aac"
            or abs(duration - float(audio["duration"])) > .25 or path.stat().st_size < 48000):
        raise ValueError("Invalid film streams")
    # Decode both streams. A valid header alone cannot establish playability.
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-threads", "2",
                    "-i", str(path), "-f", "null", "-"], check=True)
    return dict(seconds=duration, cues=timeline(captions.read_text(encoding="utf-8"), duration),
                video_sha256=sha256(path.read_bytes()).hexdigest(),
                vtt_sha256=sha256(captions.read_bytes()).hexdigest())


def audit(originals, output):
    names = set(CLIP_NAMES) | {p.stem for p in originals.glob("*.mp4")}
    if len(names) != 55:
        raise ValueError("Expected 55 lessons")
    catalog = {}
    for slug in sorted(names):
        folder = originals if slug in {"median", "chart", "research", "change"} else output
        try:
            catalog[slug] = inspect_clip(folder / (slug + ".mp4"))
        except (ValueError, OSError, subprocess.CalledProcessError) as error:
            raise ValueError(f"{slug}: {error}") from error
    (output / "media-checks.json").write_text(json.dumps(catalog, indent=2)+"\n")
    print("Decoded and checked", len(catalog), "lesson videos")


if __name__ == "__main__":
    audit(Path("originals"), Path("static/lessons"))
