#!/bin/sh
cd "$(dirname "$0")"
/bin/sh ./stop.sh
mntroot rw
rm -f /etc/upstart/wakepanel.conf
mntroot ro
