#!/bin/sh
# Opens the dashboard in the browser (Mac/Linux):
#     ./dashboard.sh --output <the folder given to run>
# Needs Streamlit:  pip install -r requirements.txt
DIR="$(cd "$(dirname "$0")" && pwd)"
OUT="output"
if [ "$1" = "--output" ] && [ -n "$2" ]; then OUT="$2"; fi
# Make the output path absolute, then start in the project folder so
# Streamlit finds the theme in .streamlit/config.toml.
case "$OUT" in /*) ;; *) OUT="$(pwd)/$OUT" ;; esac
cd "$DIR" || exit 1
if command -v python3 >/dev/null 2>&1 && python3 -c 'import streamlit' >/dev/null 2>&1; then PY=python3; else PY=python; fi
exec "$PY" -m streamlit run dashboard/app.py -- --output "$OUT"
