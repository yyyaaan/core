#!/bin/sh
# start at boot via upstart (like onlinescreensaver's enable.sh)
cd "$(dirname "$0")"
mntroot rw
cp wakepanel.conf /etc/upstart/
mntroot ro
/bin/sh ./stop.sh
start wakepanel
