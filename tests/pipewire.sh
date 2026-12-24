#!/bin/bash
# rfsound's streams with PipeWire and its session manager: connected to our own devices and nothing else?
# In clean systems, touches nothing on the PC. Needs docker, about 1 minute.   tests/pipewire.sh [image...]
cd "$(dirname "$0")/.." || exit 1
if [ "$1" = --inside ]; then
	export DEBIAN_FRONTEND=noninteractive
	(apt-get update -qq; apt-get install -y -qq --no-install-recommends pipewire pipewire-pulse wireplumber \
		pipewire-bin pulseaudio-utils python3 dbus) >/dev/null 2>&1
	# Debian 12's session manager ends without a login service, because of its bluetooth part
	if [ -d /usr/share/wireplumber/bluetooth.lua.d ]; then
		rm -f /usr/share/wireplumber/bluetooth.lua.d/*
		echo "-- empty" >/usr/share/wireplumber/bluetooth.lua.d/00-empty.lua
	fi
	useradd -m u
	mkdir -p ~u/.config/pipewire/pipewire.conf.d
	# "desktop" stands for the PC's speakers
	echo 'context.objects = [ { factory = adapter args = { factory.name = support.null-audio-sink node.name = desktop
		media.class = Audio/Sink audio.position = [ FL FR ] priority.session = 1000 object.linger = true } } ]' \
		>~u/.config/pipewire/pipewire.conf.d/desktop.conf
	chown -R u ~u
	exec su u -c 'export XDG_RUNTIME_DIR=$HOME/run; mkdir -m700 $XDG_RUNTIME_DIR; timeout 60 dbus-run-session -- bash -c "
		pipewire 2>/dev/null & sleep 0.5; pipewire-pulse 2>/dev/null & sleep 0.5; wireplumber 2>/dev/null & sleep 2
		python3 tests/pipewire_routing.py; e=\$?; kill \$(jobs -p); exit \$e"'
fi
[ $# = 0 ] && set -- debian:12 debian:13 ubuntu:24.04
logs=$(mktemp -d)
for i; do
	(docker run --rm -v "$PWD:/src:ro" -w /src "$i" bash tests/pipewire.sh --inside >"$logs/${i/:/-}" 2>&1; echo $? >"$logs/${i/:/-}.code") &
done
wait
bad=0
for i; do
	[ "$(cat "$logs/${i/:/-}.code")" = 0 ] || bad=1
	echo "== $i"; cat "$logs/${i/:/-}"
done
exit $bad
