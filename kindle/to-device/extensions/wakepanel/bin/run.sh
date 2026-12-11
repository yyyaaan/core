#!/bin/sh
# Foreground run (upstart); start.sh backgrounds it. NiLuJe's python3 may not be on upstart's PATH.
cd "$(dirname "$0")"
PY=`command -v python3 2>/dev/null || echo /mnt/us/python3/bin/python3`
exec "$PY" -u wakepanel.py "$@" >> /tmp/wakepanel.log 2>&1
