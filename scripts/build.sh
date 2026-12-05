#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
"${CC:-cc}" -std=c99 -O3 -shared -fPIC native/pomodoro_sand.c -o native/pomodoro_sand-v6.so -lm
"${PYTHON:-python3}" scripts/make_chime.py
