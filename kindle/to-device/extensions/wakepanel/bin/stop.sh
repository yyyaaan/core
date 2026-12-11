#!/bin/sh
PATH=$PATH:/sbin:/usr/sbin  # upstart start/stop; not on an SSH PATH
stop wakepanel 2>/dev/null
PID=`cat /tmp/wakepanel.lock 2>/dev/null`
# only if that pid is still the daemon (pids get reused)
if [ -n "$PID" ] && grep -q wakepanel.py /proc/$PID/cmdline 2>/dev/null; then
	kill $PID
	sleep 1
fi
# in case it died while it had the UI paused
if [ -e /tmp/wakepanel.paused ]; then
	killall -CONT cvm
	rm -f /tmp/wakepanel.paused
fi
