#!/bin/sh
stop wakepanel 2>/dev/null
[ -s /tmp/wakepanel.lock ] && kill `cat /tmp/wakepanel.lock` 2>/dev/null
sleep 1
killall -CONT cvm 2>/dev/null  # in case it died with the UI paused
