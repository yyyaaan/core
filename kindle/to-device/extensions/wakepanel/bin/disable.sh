#!/bin/sh
stop wakepanel 2>/dev/null
mntroot rw
rm -f /etc/upstart/wakepanel.conf
mntroot ro
