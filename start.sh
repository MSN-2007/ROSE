#!/bin/sh
# Starts ROSE, installing what it needs the first time.
cd "$(dirname "$0")" || exit 1
[ -x .venv/bin/python ] || python3 setup.py || exit 1
exec .venv/bin/python main.py "$@"
