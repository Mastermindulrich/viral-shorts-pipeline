#!/bin/bash
# Opens Anime Studio at http://127.0.0.1:8765. First run sets everything up; later runs just start it.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  PY=""
  for candidate in python3.13 python3.12 python3.11 python3; do
    if command -v "$candidate" >/dev/null && "$candidate" -c 'import sys; sys.exit(sys.version_info < (3, 11))'; then
      PY="$candidate"; break
    fi
  done
  if [ -z "$PY" ]; then
    echo 'Python 3.11 or newer is required. Install it with: brew install python@3.12'
    read -r -p 'Press Return to close.'; exit 1
  fi
  "$PY" -m venv .venv || exit 1
fi
if ! .venv/bin/python -c 'import anthropic, fal_client, PIL, googleapiclient' 2>/dev/null; then
  echo 'Installing Anime Studio components (one time)...'
  .venv/bin/python -m pip install -q --upgrade pip
  .venv/bin/python -m pip install -q -r requirements.txt -r requirements-studio.txt || exit 1
fi
command -v ffmpeg >/dev/null || [ -x /opt/homebrew/bin/ffmpeg ] || echo 'FFmpeg is missing: brew install ffmpeg'
export PATH="/opt/homebrew/opt/ffmpeg-full/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"
if curl -s -o /dev/null http://127.0.0.1:8765/api/state; then
  open http://127.0.0.1:8765
elif .venv/bin/python app_runtime.py install-studio; then
  echo 'Anime Studio now starts by itself when you log in. You can close this window.'
else
  echo 'Auto-start could not be set up; running the studio in this window instead (keep it open).'
  exec .venv/bin/python -m anime_studio serve
fi
