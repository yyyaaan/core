#!/bin/sh
cd "$(dirname "$0")"
if [ ! -s ../key ]; then
	eips 1 38 "wakepanel: missing extensions/wakepanel/key"
	exit 1
fi
/bin/sh ./run.sh &
