#!/usr/bin/env bash
# Start Sift. Arguments go to the program: ./start.sh --demo, ./start.sh --port 8766
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  ./install.sh || exit 1
fi
exec .venv/bin/python -m sift "$@"
