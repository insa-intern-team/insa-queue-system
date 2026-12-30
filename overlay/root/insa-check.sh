#!/bin/sh
echo "== cmdline";  cat /proc/cmdline
echo "== xkb data"; ls /usr/share/X11/xkb | head -3
echo "== browser";  ps | grep "[c]og"
echo "== /dev/dri"; ls /dev/dri
echo "== EGL errors in kiosk.log (0 is good)"; grep -c EGL_NOT_INITIALIZED /tmp/kiosk.log
echo "== kiosk.log (first 20 lines)"; head -n 20 /tmp/kiosk.log
echo "== sound cards"; aplay -l 2>&1 | head -12
echo "== voice clips (am / en)"; ls /opt/insa-queue/static/voice/am | wc -l; ls /opt/insa-queue/static/voice/en | wc -l
echo "== PLAYING A VOICE CLIP NOW - you should hear it from the TV"
mpg123 -q /opt/insa-queue/static/voice/en/intro.mp3 2>&1 | head -3
echo "== queue server"; wget -qO- http://127.0.0.1/api/state | head -c 160; echo
