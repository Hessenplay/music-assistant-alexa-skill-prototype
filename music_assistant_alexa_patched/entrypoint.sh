#!/bin/sh
set -eu
/app/venv/bin/python /usr/local/lib/ma-alexa-import.py
exec /app/venv/bin/python /usr/local/lib/ma-managed-pairing-options.py "$@"
