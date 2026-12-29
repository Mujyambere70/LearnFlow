"""Render microlectures during image build. No network or student data."""
import os
import re
import subprocess
import sys
import textwrap
import wave
from hashlib import sha256
import json
from urllib.request import urlopen
import time
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from python_track import TRACK

DEST = Path(os.getenv("FILM_DIR", ROOT / "static" / "lessons")).resolve()
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans"
GREEN = "#93f2ba"
WHITE = "#f3fbf9"


def draw_frame(item, scene, path):
    img = Image.new("RGB", (1280, 720), "#0b2928")
    d = ImageDraw.Draw(img)

    def label(x, y, text, size, color=WHITE, style="", limit=1140):
        while size > 14:
            font = ImageFont.truetype(FONT + style + ".ttf", size)
            if d.textlength(text, font=font) <= limit:
                break
            size -= 1
        d.text((x, y), text, fill=color, font=font)

    label(64, 36, "LearnFlow    /    PYTHON " + item["slug"][2] + "    /    " + item["slug"][-2:], 26, GREEN, "-Bold")
    label(64, 90, item["title"], 52, WHITE, "-Bold")
    d.rounded_rectangle((56, 184, 1224, 645), 25, fill="#102021")
    label(90, 211, ["01   PREDICT", "02   TRACE", "03   YOUR TURN"][scene], 26, GREEN, "-Bold")
    if scene < 2:
        lines = item["code"].splitlines()
        space = (354 if scene == 0 else 284) // len(lines)
        for i, line in enumerate(lines):
            y = 266 + i * min(64, space)
            label(89, y + 3, str(i+1), 22, "#86b7ac", "Mono")
            label(144, y, line, min(43, space-5), WHITE, "Mono", 1030)
        if scene:
            d.rounded_rectangle((81, 554, 1196, 625), 14, fill="#18443c")
            label(107, 569, "OUT", 30, GREEN, "-Bold")
            label(224, 564, item["output"], 37, WHITE, "Mono", 920)
    else:
        for i, line in enumerate(textwrap.wrap(item["narration"][2], 45)):
            label(90, 282+i*53, line, 42, limit=1080)
    for i in range(3):
        x = 56 + i * 394
        d.rounded_rectangle((x, 676, x+380, 684), 4, fill=GREEN if i <= scene else "#365c58")
    img.save(path, compress_level=1)


def stamp(ms):
    return f"{ms//3600000:02}:{ms//60000%60:02}:{ms//1000%60:02}.{ms%1000:03}"


def seconds(clock):
    if not re.fullmatch(r"[0-9]{2,}:[0-5][0-9]:[0-5][0-9]\.[0-9]{3}", clock):
        raise ValueError("Invalid caption time")
    hours, minutes, rest = clock.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(rest)


MODEL = "en_US-ljspeech-medium.onnx"
RATE = 22050
FPS = 4



def voice_files():
    root = Path(os.getenv("VOICE_DIR", "."))
    for name, digest in [(MODEL, "6f52a751e2349abe7a76735eb09dc1875298c77ea2342ffd2fef79ff81b87f22"),
                         (MODEL+".json", "141d612cc0a95ed7efc1ca936b845c2364967f2e9217c5dbfcf69fc4d6c65860")]:
        path = root / name
        if not path.exists():
            url = "https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/ljspeech/medium/" + name
            for attempt in range(3):
                try:
                    with urlopen(url, timeout=150) as response:
                        data = response.read(70000000)
                    if sha256(data).hexdigest() != digest:
                        raise ValueError("Unexpected voice model")
                    path.write_bytes(data)
                    break
                except OSError:
                    if attempt == 2:
                        raise
                    time.sleep(3)
        if sha256(path.read_bytes()).hexdigest() != digest:
            raise ValueError("Invalid voice asset")
    return root


def narrator():
    import onnxruntime as ort
    ort.disable_telemetry_events()
    from piper import PiperVoice, PiperConfig
    root = voice_files()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 2
    opts.inter_op_num_threads = 1
    return PiperVoice(config=PiperConfig.from_dict(json.loads((root/(MODEL+".json")).read_text())),
                      session=ort.InferenceSession(str(root/MODEL), sess_options=opts, providers=["CPUExecutionProvider"]))


def revoice(folder, voice):
    # Original slides are static. Sample the center of each chapter and
    # preserve all of its words, even where an old caption crossed a sentence.
    for slug in ("variables", "lists", "decisions", "loops", "functions", "planner"):
        transcript = (folder/(slug+".vtt")).read_text().splitlines()
        cues = [line for line in transcript if line and line != "WEBVTT" and "-->" not in line]
        times = [seconds(line.split(" --> ")[1]) for line in transcript if "-->" in line]
        widths = {"decisions": [2,2,2,3], "loops": [2,2,3,2]}.get(slug, [2,2,2,2])
        if sum(widths) != len(cues):
            raise ValueError(slug)
        scripts, centers = [], []
        pos, previous = 0, 0
        for width in widths:
            scripts.append(" ".join(cues[pos:pos+width]))
            pos += width
            end = times[pos-1]
            centers.append((end+previous)/2)
            previous = end
        build(dict(slug=slug, narration=scripts, centers=centers, original=folder/(slug+".mp4")), voice)


def level_adjustment(loudness, peak):
    """Aim for -17 LUFS on outliers, leaving headroom for AAC overshoot."""
    if -22 < loudness < -12 and peak <= -0.5:
        return 0
    if loudness >= -12 or peak > -0.5:
        return min(-17 - loudness, -1.5 - peak)
    # Gain is applied before the limiter so isolated peaks cannot block
    # recovery of an otherwise quiet recording.
    return min(12, -17 - loudness)


def build(item, voice):
    slug = item["slug"]
    with TemporaryDirectory() as work:
        base = Path(work)
        cues = ["WEBVTT\n"]
        samples = frames = 0
        with wave.open(str(base/"talk.wav"), "wb") as audio, (base/"slides").open("wb") as slides:
            audio.setparams((1, 2, RATE, 0, "NONE", "NONE"))
            for i, script in enumerate(item["narration"]):
                if "original" in item:
                    subprocess.run(["ffmpeg","-v","error","-y","-ss",str(item["centers"][i]),
                                    "-i",str(item["original"]),"-frames:v","1",str(base/"slide.png")],check=True)
                else:
                    draw_frame(item, i, base/"slide.png")
                for sentence in re.split(r"(?<=[.!?]) +", script):
                    spoken = sentence
                    for term, sound in [("SQLite","S Q L light"),("SQL ","S Q L "),("CSV","C S V"),
                                        ("JSON","Jason"),("Boolean","boo lean"),("PyJudge","Pie Judge"),
                                        ("NumPy","num pie"),("async","ay sink"),("dot py","dot pie")]:
                        spoken = spoken.replace(term, sound)
                    data = b"".join(chunk.audio_int16_bytes for chunk in voice.synthesize(spoken, syn_config=SPEECH))
                    if not data:
                        raise ValueError(slug)
                    audio.writeframes(data)
                    start = samples
                    samples += len(data)//2
                    # Balance phrases and weight their time by character count.
                    length = len(sentence)
                    lines = textwrap.wrap(sentence, min(72, length//(length//72+1)+7))
                    offset = 0
                    left = start
                    for line in lines:
                        offset += len(line)
                        right = start + (samples-start)*offset//length
                        cues.append(f"{stamp(left*1000//RATE)} --> {stamp(right*1000//RATE)}\n{line}\n")
                        left = right
                        offset += 1
                    audio.writeframes(bytes(2*3300))
                    samples += 3300
                audio.writeframes(bytes(2*7700))
                samples += 7700
                frame = (base/"slide.png").read_bytes()
                until = round(samples*FPS/RATE)
                for _ in range(frames, until):
                    slides.write(frame)
                frames = until
        target = DEST/(slug+".mp4")
        # Match the final decoded signal, including any overshoot from AAC.
        # Retry from lossless narration, never from a previous lossy encode.
        gain = 0
        for attempt in range(4):
            trim = f",volume={gain:.2f}dB" if gain else ""
            subprocess.run(["ffmpeg","-nostdin","-loglevel","error","-y","-f","image2pipe","-framerate",str(FPS),
                            "-vcodec","png","-i","slides","-i","talk.wav","-vf","format=yuv420p",
                            "-c:v","libx264","-threads","2","-preset","veryfast","-crf","20",
                            "-af","highpass=f=70,loudnorm=I=-16:LRA=7:TP=-2,aresample=44100"+trim+
                            ",alimiter=limit=0.65:level=false:latency=true","-ar","44100",
                            "-c:a","aac","-b:a","96k","-movflags","+faststart",str(target)], cwd=work, check=True)
            meta = json.loads(subprocess.check_output(["ffprobe","-v","error","-show_entries",
                              "stream=codec_name,duration","-of","json",str(target)]))
            video, sound = meta["streams"]
            if (video["codec_name"] != "h264" or sound["codec_name"] != "aac" or
                    max(abs(float(stream["duration"])-samples/RATE) for stream in (video,sound)) > .2):
                raise ValueError("Invalid render " + slug)
            # Check the decoded AAC stream since encoding can add new peaks.
            meter = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(target),
                                    "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                                   capture_output=True, text=True, check=True).stderr.split("Summary:")[-1]
            loudness = float(re.search(r"I:\s+(-?[0-9.]+) LUFS", meter)[1])
            peak = float(re.search(r"Peak:\s+(-?[0-9.]+) dBFS", meter)[1])
            correction = level_adjustment(loudness, peak)
            if not correction:
                break
            gain += correction
            print(slug, "pass", attempt+1, "LUFS", loudness, "peak", peak, "dBTP", flush=True)
        if peak >= 0 or not -22 < loudness < -12:
            raise ValueError(f"{slug} outside speech limits ({peak} dBTP, {loudness} LUFS)")
        (DEST/(slug+".vtt")).write_text("\n".join(cues))
        print(slug, round(samples/RATE,1), loudness, peak, flush=True)


if __name__ == "__main__":
    DEST.mkdir(parents=True, exist_ok=True)
    if sys.argv[1:] == ["--fetch"]:
        voice_files()
        sys.exit(0)
    speaker = narrator()
    from piper import SynthesisConfig
    SPEECH = SynthesisConfig(length_scale=1.04, noise_scale=.52, noise_w_scale=.5, volume=.8)
    for items in TRACK.values():
        for row in items:
            if row["slug"].startswith(os.getenv("FILM_PREFIX","")):
                build(row, speaker)

    if os.getenv("ORIGINAL_FILMS"):
        revoice(Path(os.environ["ORIGINAL_FILMS"]), speaker)
