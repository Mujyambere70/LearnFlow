#!/usr/bin/env bash
# Exercise real browser decoding across a long silent practice interval.
set -euo pipefail
cd "$(dirname "$0")/.."
work=$(mktemp -d)
trap 'rm -f "$work/pause.mp4"; rmdir "$work"' EXIT
ffmpeg -v error -i static/lessons/variables.mp4 \
  -filter_complex '[0:v]fps=1,scale=320:-2,tpad=stop_mode=clone:stop_duration=2670,trim=duration=2699[v];[0:a]aresample=16000,asplit=2[first][last];[first]apad=whole_dur=2640[pad];[pad][last]concat=n=2:v=0:a=1,apad=whole_dur=2699,atrim=duration=2699[a]' \
  -map '[v]' -map '[a]' -c:v libx264 -threads 2 -preset ultrafast -pix_fmt yuv420p \
  -c:a aac -b:a 48k -movflags +faststart "$work/pause.mp4"
LEARNFLOW_PAUSE_FIXTURE="$work/pause.mp4" python tools/video_check.py
