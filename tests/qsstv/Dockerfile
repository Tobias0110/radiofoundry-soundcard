# QSSTV on a virtual screen, for run.sh
FROM ubuntu:24.04
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    qsstv xvfb xdotool imagemagick libasound2-plugins pulseaudio-utils openbox fonts-dejavu-core
USER ubuntu
