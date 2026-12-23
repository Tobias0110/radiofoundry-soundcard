#!/bin/bash
# QSSTV in a container on a virtual screen, using the PC's running rfsound. The desktop and your own QSSTV settings are
# not touched. It keys the radio only when its transmit button is pressed (xdotool below).
#   tests/qsstv/run.sh FOLDER [NAME [PORT]]     NAME and PORT: [audio] name and rigctl_port of a second rfsound
# FOLDER becomes QSSTV's home: received pictures are in FOLDER/qsstv/rx_sstv, pictures to send can be put there.
#   docker exec rfsound-qsstv import -window root /home/ubuntu/shot.png        a screenshot, in FOLDER
#   docker exec rfsound-qsstv xdotool mousemove 369 216 click 1                a click: here the Transmit tab
#   docker rm -f rfsound-qsstv                                                 end
set -e
here=$(cd "$(dirname "$0")" && pwd)
mkdir -p "$1"
home=$(cd "$1" && pwd) name=${2:-rfsound} port=${3:-4532}
docker build -q -t rfsound-qsstv "$here" >/dev/null
mkdir -p "$home/.config/ON4QZ" "$home/qsstv/rx_sstv"
sed "s/\"rfsound_/\"${name}_/" "$here/../../packaging/60-rfsound.conf" >"$home/alsa.conf"
# The model's name must match exactly, or QSSTV ends with "Hash collision!!! Fatal error!!"
cat >"$home/.config/ON4QZ/qsstv_9.0.conf" <<EOF
[SOUND]
alsaSelected=true
inputAudioDevice=radiofoundry -- RadioFoundry radio
outputAudioDevice=radiofoundry -- RadioFoundry radio

[radio1]
enableCAT=true
radioModel="    2 Hamlib,NET rigctl"
serialPort=127.0.0.1:$port
txOnDelay=0.3

[RX]
autoSave=true
EOF
docker rm -f rfsound-qsstv >/dev/null 2>&1 || true
docker run -d --name rfsound-qsstv --network host -u "$(id -u)" -v "$home:/home/ubuntu" -e HOME=/home/ubuntu \
	-v "$XDG_RUNTIME_DIR/pulse:/run/pulse" -e PULSE_SERVER=unix:/run/pulse/native \
	-v "$home/alsa.conf:/etc/alsa/conf.d/60-rfsound.conf:ro" -e DISPLAY=:77 -e QT_X11_NO_MITSHM=1 rfsound-qsstv \
	bash -c 'Xvfb :77 -screen 0 1280x900x24 & sleep 1; openbox & sleep 0.5; qsstv >$HOME/qsstv.log 2>&1' >/dev/null
sleep 6
docker exec rfsound-qsstv import -window root /home/ubuntu/shot.png
echo "running; screenshot in $home/shot.png"
