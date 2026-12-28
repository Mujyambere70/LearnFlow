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
from python_track import CLIP_NAMES
from pathlib import Path
assert len(CLIP_NAMES) == 45
for slug in CLIP_NAMES:
    stem = Path("/app/static/lessons", slug)
    assert stem.with_suffix(".mp4").stat().st_size > 48000
    assert stem.with_suffix(".vtt").read_text().startswith("WEBVTT")
print("LearnFlow 1.5.1 container OK")
' 2>/dev/null; then exit 0; fi
    sleep 1
done
docker logs "$id"
exit 1
