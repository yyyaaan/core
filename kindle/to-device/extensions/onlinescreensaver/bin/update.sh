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
	echo "wirelessEnable=`lipc-get-prop com.lab126.cmd wirelessEnable 2>&1` cmState=`lipc-get-prop com.lab126.wifid cmState 2>&1`"
}

# timer wakes leave Wi-Fi down; keep powerd from suspending while we reconnect
OUT=`lipc-set-prop -i com.lab126.powerd deferSuspend 120 2>&1` || logger "deferSuspend failed: $OUT"

CONNECTED=0
if wait_for_network 10; then
	CONNECTED=1
else
	logger "No network after wake ($(wifi_state)), restarting WiFi"
	lipc-set-prop com.lab126.cmd wirelessEnable 0
	sleep 2
	lipc-set-prop com.lab126.cmd wirelessEnable 1
	if wait_for_network ${NETWORK_TIMEOUT}; then
		CONNECTED=1
		logger "Network back after WiFi restart"
	else
		logger "No internet connection after WiFi restart, aborting ($(wifi_state))"
	fi
fi

if [ 1 -eq $CONNECTED ]; then
	if curl -kl $IMAGE_URI -o $TMPFILE; then
		mv $TMPFILE $SCREENSAVERFILE
		logger "Screen saver image file updated"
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
                     eips 40 39 "Batt:${batt}%"
                )
	else
		logger "Error updating screensaver"
		if [ 1 -eq $DONOTRETRY ]; then
			touch $SCREENSAVERFILE
		fi
	fi
fi

# disable wireless if necessary
if [ 1 -eq $DISABLE_WIFI ]; then
	logger "Disabling WiFi"
	lipc-set-prop com.lab126.cmd wirelessEnable 0
fi
