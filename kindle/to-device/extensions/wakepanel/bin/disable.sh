#!/bin/sh
PATH=$PATH:/sbin:/usr/sbin  # upstart start/stop; not on an SSH PATH
cd "$(dirname "$0")"
/bin/sh ./stop.sh
mntroot rw
rm -f /etc/upstart/wakepanel.conf
mntroot ro
