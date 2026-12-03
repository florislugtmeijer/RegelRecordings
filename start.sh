#!/bin/zsh
# Start RegelRecordings. Eerste keer: installeert wat nodig is.
set -e
cd "$(dirname "$0")"

for tool in whisper-cli ffmpeg; do
  if ! command -v $tool >/dev/null; then
    echo "Installeren: whisper-cpp en ffmpeg (Homebrew)…"
    brew install whisper-cpp ffmpeg
    break
  fi
done

# Python 3.10 of nieuwer; de app gebruikt alleen de standaardbibliotheek.
PY=$(command -v python3.13 || command -v python3.12 || command -v python3.11 || command -v python3.10 || true)
if [ -z "$PY" ]; then
  echo "Python 3.10 of nieuwer is nodig: brew install python@3.12"
  exit 1
fi

exec "$PY" -m app
