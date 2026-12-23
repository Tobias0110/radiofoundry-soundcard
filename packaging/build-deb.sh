#!/bin/sh
# Builds dist/radiofoundry-soundcard_<version>_all.deb. Needs only dpkg-deb
set -eu
cd "$(dirname "$0")/.."
version=$(sed -n 's/^__version__ = "\(.*\)"/\1/p' rfsound/__init__.py)
name=radiofoundry-soundcard
root=$(mktemp -d)
trap 'rm -rf "$root"' EXIT
chmod 755 "$root"

install -d "$root/usr/lib/rfsound/rfsound" "$root/usr/bin" "$root/DEBIAN"
install -m 644 rfsound/*.py "$root/usr/lib/rfsound/rfsound/"
printf '#!/bin/sh\nPYTHONPATH=/usr/lib/rfsound PYTHONDONTWRITEBYTECODE=1 exec /usr/bin/python3 -m rfsound "$@"\n' > "$root/usr/bin/rfsound"
chmod 755 "$root/usr/bin/rfsound"
install -D -m 644 packaging/rfsound.service "$root/usr/lib/systemd/user/rfsound.service"
install -D -m 644 packaging/60-rfsound.conf "$root/etc/alsa/conf.d/60-rfsound.conf"
install -D -m 644 README.md "$root/usr/share/doc/$name/README.md"
install -D -m 644 LICENSE "$root/usr/share/doc/$name/copyright"

echo /etc/alsa/conf.d/60-rfsound.conf > "$root/DEBIAN/conffiles"
cat > "$root/DEBIAN/control" <<EOF
Package: $name
Version: $version
Architecture: all
Section: hamradio
Priority: optional
Maintainer: RadioFoundry sound card authors <noreply@localhost>
Depends: python3 (>= 3.9), pulseaudio-utils, libasound2-plugins, pipewire-pulse | pulseaudio
Recommends: libhamlib-utils
Description: RadioFoundry radios as a sound card
 Makes a radio with RadioFoundry firmware, connected by USB in network mode,
 appear as a sound card for Direwolf, QSSTV and other programs, with PTT over
 Hamlib.
EOF
install -m 755 packaging/postinst "$root/DEBIAN/postinst"
install -m 755 packaging/prerm "$root/DEBIAN/prerm"
mkdir -p dist
dpkg-deb --root-owner-group --build "$root" "dist/${name}_${version}_all.deb"
