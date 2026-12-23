#!/bin/bash
# The .deb in clean systems with PulseAudio: install, start, unit tests, end-to-end test with Direwolf, remove.
# Transmits nothing and leaves the PC's own sound alone. Needs docker. All images at once, about 2 minutes.
#   tests/containers.sh [image...]
cd "$(dirname "$0")/.." || exit 1
if [ "$1" = --inside ]; then
	set -e
	export DEBIAN_FRONTEND=noninteractive
	apt-get update -qq >/dev/null
	apt-get install -y -qq --no-install-recommends pulseaudio direwolf python3-pytest libhamlib-utils ./dist/*.deb \
		>/tmp/apt.log 2>&1 || { tail -20 /tmp/apt.log; exit 1; }
	useradd -m u
	cp -r . ~u/src
	chown -R u ~u/src
	su u -c 'cd ~/src; export XDG_RUNTIME_DIR=$HOME/run; mkdir -m700 $XDG_RUNTIME_DIR
		pulseaudio --start --exit-idle-time=-1 2>/dev/null          # its exit code says nothing
		rfsound run 2>/dev/null &
		for i in 1 2 3 4 5 6 7 8 9 10; do sleep 1; rfsound status | grep "card *ready" && break; done
		[ "$i" = 10 ] && exit 1
		rfsound stop; sleep 1
		python3 -m pytest -q -p no:cacheprovider || exit 1
		timeout 90 python3 tests/e2e_direwolf.py'
	apt-get remove -y -qq radiofoundry-soundcard >/dev/null 2>&1
	test ! -e /usr/bin/rfsound && test ! -e /usr/lib/rfsound && echo "removed cleanly"
	exit
fi
rm -f dist/*.deb
packaging/build-deb.sh >/dev/null || exit 1
[ $# = 0 ] && set -- debian:12 debian:13 ubuntu:22.04 ubuntu:24.04
logs=$(mktemp -d)
for i; do
	(docker run --rm -v "$PWD:/src:ro" -w /src "$i" bash tests/containers.sh --inside >"$logs/${i/:/-}" 2>&1; echo $? >"$logs/${i/:/-}.code") &
done
wait
bad=0
for i; do
	f=$logs/${i/:/-}
	if [ "$(cat "$f.code")" = 0 ]; then echo "ok      $i  $(grep passed "$f"), $(grep -c "^ok " "$f") end-to-end checks"; else echo "FAILED  $i"; cat "$f"; bad=1; fi
done
exit $bad
