#!/bin/sh
#
##############################################################################
#
# Fetch weather screensaver from a configurable URL.

# change to directory of this script
cd "$(dirname "$0")"

# load configuration
if [ -e "config.sh" ]; then
	source ./config.sh
else
	TMPFILE=/tmp/tmp.onlinescreensaver.png
fi

# load utils
if [ -e "utils.sh" ]; then
	source ./utils.sh
else
	echo "Could not find utils.sh in `pwd`"
	exit
fi

# do nothing if no URL is set
if [ -z $IMAGE_URI ]; then
	logger "No image URL has been set. Please edit config.sh."
	return
fi

# enable wireless if it is currently off
if [ 0 -eq `lipc-get-prop com.lab126.cmd wirelessEnable` ]; then
	logger "WiFi is off, turning it on now"
	lipc-set-prop com.lab126.cmd wirelessEnable 1
	DISABLE_WIFI=1
fi

# ping until up; $1 = attempts (~1-2 s each)
wait_for_network () {
	TRIES=$1
	while [ $TRIES -gt 0 ]; do
		/bin/ping -c 1 -W 1 $TEST_DOMAIN > /dev/null 2>&1 && return 0
		TRIES=$(($TRIES-1))
		sleep 1
	done
	return 1
}

wifi_state () {
	echo "wirelessEnable=`lipc-get-prop com.lab126.cmd wirelessEnable 2>&1` cmState=`lipc-get-prop com.lab126.wifid cmState 2>&1` wifid.enable=`lipc-get-prop com.lab126.wifid enable 2>&1`"
}

# diagnostics for timer wakes, where Wi-Fi stays down
diag () {
	logger "diag: powerd=[`lipc-get-prop com.lab126.powerd status 2>&1 | head -1`]"
	logger "diag: wlan0=[`ifconfig wlan0 2>&1 | grep -o -e 'UP' -e 'inet addr:[0-9.]*' | tr '\n' ' '`]"
}

# Timer wakes keep Wi-Fi off (cmState=NA; restarting it doesn't help), manual wakes reconnect.
# So wake the UI like the power button does, fetch, then go back to the screensaver.
CONNECTED=0
RESLEEP=0
if wait_for_network 1; then
	CONNECTED=1
else
	# in screensaver (timer wake) Wi-Fi never comes back on its own: wake the UI right away
	if lipc-get-prop com.lab126.powerd status | grep -q "Screen Saver"; then
		logger "Timer wake, waking UI"
		touch /tmp/wakepanel.skip  # don't open the wake panel for this wake
		lipc-set-prop -i com.lab126.powerd wakeUp 1
		RESLEEP=1
	fi
	if wait_for_network ${NETWORK_TIMEOUT}; then
		CONNECTED=1
		logger "Network up"
	else
		logger "No internet connection after ${NETWORK_TIMEOUT} attempts, aborting ($(wifi_state))"
		diag
	fi
fi

# battery % for py-play's footer
BATT=`lipc-get-prop com.lab126.powerd battLevel 2>/dev/null`
case "$IMAGE_URI" in *\?*) SEP="&" ;; *) SEP="?" ;; esac
FETCH_URI="$IMAGE_URI${BATT:+${SEP}batt=$BATT}"

# -f: HTTP errors fail instead of saving an error page as the PNG
fetch_image () {
	for TRY in 1 2 3; do
		curl -fsSkL -m 30 "$FETCH_URI" -o $TMPFILE && return 0
		logger "Download attempt $TRY failed"
		sleep 3
	done
	return 1
}

if [ 1 -eq $CONNECTED ]; then
	if fetch_image; then
		mv $TMPFILE $SCREENSAVERFILE
		logger "Screen saver image file updated"
		if [ -n "$PANEL_URI" ] && curl -fsS -m 15 "$PANEL_URI${BATT:+?batt=$BATT}" -o /tmp/wakepanel.timer; then
			mv /tmp/wakepanel.timer /tmp/wakepanel.png
		fi
                # refresh screen
                lipc-get-prop com.lab126.powerd status | grep "Screen Saver" && (
                     logger "Updating image on screen"
                     eips -f -g $SCREENSAVERFILE
                     batt=`powerd_test -s | awk -F: '/Battery Level: / {print $2}' | awk -F' |%' '{print $2}'`
# Create json for POST
generate_post_data()
{
  cat<<EOF
{
  "kindle_battery":"$batt"
}
EOF
}
                     # If WEBHOOKADR has been defined, send data
					 if [ -n "$WEBHOOKADR" ]; then
                       curl -X POST -k -d "$(generate_post_data)" -H 'Content-Type: application/json' $WEBHOOKADR
                     fi
                )
	else
		logger "Error updating screensaver"
		if [ "1" = "$DONOTRETRY" ]; then
			touch $SCREENSAVERFILE
		fi
	fi
fi

# back to the screensaver, which shows the new image
if [ 1 -eq $RESLEEP ]; then
	logger "Back to screensaver"
	lipc-set-prop -i com.lab126.powerd powerButton 1
	sleep 2
	rm -f /tmp/wakepanel.skip
fi

# disable wireless if necessary
if [ 1 -eq $DISABLE_WIFI ]; then
	logger "Disabling WiFi"
	lipc-set-prop com.lab126.cmd wirelessEnable 0
fi
