#!/bin/sh
set -eu
/app/venv/bin/python /usr/local/lib/ma-alexa-import.py
exec /usr/local/bin/entrypoint.sh "$@"
