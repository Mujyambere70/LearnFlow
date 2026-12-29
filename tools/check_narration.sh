#!/usr/bin/env bash
# Use only bundled lesson narration. Fill 44:59 without an artificial silence.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -f "$work/audio.wav" "$work/lesson.mp4"; rmdir "$work"' EXIT
for clip in static/lessons/{variables,lists,loops,decisions,functions,planner}.mp4 static/lessons/py[123]-*.mp4; do
    [[ -f "$clip" ]] || continue
    ffmpeg -v error -nostdin -i "$clip" -vn -ar 16000 -ac 1 -f s16le -
done | ffmpeg -v error -f s16le -ar 16000 -ac 1 -i - "$work/audio.wav"
ffmpeg -v error -f lavfi -i color=size=320x180:rate=1:color=navy \
    -stream_loop -1 -i "$work/audio.wav" -t 2699 -c:v libx264 -threads 2 \
    -pix_fmt yuv420p -c:a aac -b:a 48k -movflags +faststart "$work/lesson.mp4"
LEARNFLOW_NARRATION_FIXTURE="$work/lesson.mp4" python -u tools/video_check.py
