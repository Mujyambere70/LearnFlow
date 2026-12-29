#!/usr/bin/env bash
set -euo pipefail
export SECRET_KEY
SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
id=$(docker run -d -e SECRET_KEY -e LEARNFLOW_PRODUCTION=1 \
    -e DATABASE_URL=/app/instance/smoke.db "${1:-learnflow:1.5.1}")
trap 'docker rm -f "$id" >/dev/null' EXIT
for attempt in {1..30}; do
    if docker exec "$id" python -c '
import os, json, urllib.request
assert os.getuid() == 10001
def read(path):
    with urllib.request.urlopen("http://127.0.0.1:8080" + path, timeout=4) as response:
        return response.read()
assert json.loads(read("/healthz")) == {"ok": True, "version":"1.5.1"}
assert b"password" in read("/login")
assert read("/static/vendor/opencv.wasm").startswith(b"\x00asm")
' 2>/dev/null; then break; fi
    if [[ $attempt == 30 ]]; then
        docker logs "$id"
        exit 1
    fi
    sleep 1
done
# Media failures are deterministic. Show the failing file on the first attempt.
docker exec "$id" python -c '
import json
from hashlib import sha256
from lms_store import ALL_CLIPS
from tools.python_films import seconds
from pathlib import Path
catalog = json.loads(Path("/app/static/lessons/media-checks.json").read_text())
assert set(catalog) == set(ALL_CLIPS)
for slug in ALL_CLIPS:
    stem = Path("/app/static/lessons", slug)
    assert stem.with_suffix(".mp4").stat().st_size > 48000
    for suffix, field in ((".mp4", "video_sha256"), (".vtt", "vtt_sha256")):
        assert sha256(stem.with_suffix(suffix).read_bytes()).hexdigest() == catalog[slug][field], slug
    lines = stem.with_suffix(".vtt").read_text().splitlines()
    assert lines[0] == "WEBVTT", slug
    previous = 0
    for i, line in enumerate(lines):
        if " --> " in line:
            start, end = map(seconds, line.split(" --> "))
            assert previous <= start < end and lines[i+1].strip(), (slug, line)
            previous = end
    assert previous > 0, slug
print("Verified", len(ALL_CLIPS), "lesson videos and caption timelines")
print("LearnFlow 1.5.1 container OK")
'
