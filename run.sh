#!/usr/bin/env bash

#####
# If the script stops at the wordnet step, the NLTK download probably failed because of network access. Run python -m nltk.downloader -d ~/nltk_data wordnet by hand to see the error. If build_words.py can't find WordNet, check that corpora/wordnet/ exists under your NLTK data folder.
set -euo pipefail
cd "$(dirname "$0")"

PORT="${PORT:-8090}"
export DEFAULT_DICT="${DEFAULT_DICT:-nwl2023}"
export LISTS_DIR="$PWD/lists"
export STATE_DIR="$PWD/state"
export NLTK_DATA="${NLTK_DATA:-$HOME/nltk_data}"

REBUILD=0
[ "${1:-}" = "--rebuild" ] && REBUILD=1

# Prefer Python 3.12 to match the Docker image
PY="${PYTHON:-python3.12}"
command -v "$PY" >/dev/null 2>&1 || PY=python3

# Virtual environment and pinned dependencies
if [ ! -d .venv ]; then
  "$PY" -m venv .venv
fi
# shellcheck disable=SC1091
source .venv/bin/activate
pip install -q fastapi==0.115.6 "uvicorn[standard]==0.34.0" numpy==2.2.1 nltk==3.9.1

# Word lists (first run, or when forced)
if [ "$REBUILD" = 1 ] || [ ! -f lists/dicts.json ]; then
  echo "Building word lists (first run only, takes a minute or two)..."
  mkdir -p "$NLTK_DATA"
  python -m nltk.downloader -d "$NLTK_DATA" wordnet
  if [ ! -d "$NLTK_DATA/corpora/wordnet" ] && [ -f "$NLTK_DATA/corpora/wordnet.zip" ]; then
    unzip -q -o "$NLTK_DATA/corpora/wordnet.zip" -d "$NLTK_DATA/corpora"
  fi
  python tools/fetch_lists.py data
  mkdir -p lists
  python tools/build_words.py data lists
fi

# Blocklist folder
mkdir -p state

echo "Babble Helper running at http://localhost:$PORT (Ctrl+C to stop)"
cd app
exec uvicorn main:app --host 127.0.0.1 --port "$PORT"

