# RadioFoundry sound card

Use a radio with [RadioFoundry](https://radiofoundry.org) firmware as a sound card on Linux and Windows: Direwolf, QSSTV
and other programs receive and transmit through it with nothing but the USB cable.

```
Direwolf, QSSTV ... <-> virtual sound card <-> rfsound <-> USRP over USB <-> radio
        '-- PTT (Hamlib NET rigctl) -------------'
```

## Install

Debian 12 or later, Ubuntu 22.04 or later:

```sh
cd ~/Downloads                      # the folder with the .deb file
sudo apt install ./radiofoundry-soundcard_0.1.0_all.deb
```

It starts with your desktop session. On the radio choose **Tools > USB network** ("Switch USB to network") and an **FM
channel**. Then check:

```sh
rfsound status
```

Without a desktop session (a Raspberry Pi in the attic): `sudo loginctl enable-linger $USER`.

### Windows 10 and 11

1. Install [VB-CABLE](https://vb-audio.com/Cable/), a virtual audio cable (donationware by VB-Audio), and restart.
2. In Windows' sound settings choose your **speakers** as the default output again. Otherwise every system sound goes to
   the radio.
3. Run `radiofoundry-soundcard_0.1.0_setup.exe`. It isn't signed: "More info", then "Run anyway". It starts with Windows.
4. On the radio choose **Tools > USB network** and an FM channel. Start menu > RadioFoundry sound card > **Status** names
   the two devices for your program.

If the sound card stays "not available", allow desktop apps to use the microphone in Windows' privacy settings.

Step by step, with what to check: [docs/windows-test.md](docs/windows-test.md).

**Direwolf on Windows** has no Hamlib. It receives as it is; to transmit it needs VOX and a second cable: install
[HiFi-CABLE](https://vb-audio.com/Cable/) too, restart, set `vox = yes` in the settings file (`rfsound config` names it),
and use `ADEVICE "Hi-Fi Cable Output" "CABLE Input"` without a `PTT` line.

## Set up your program

Every program needs three settings: where to play, where to record, and how to switch the radio to transmit (PTT).

| Setting | Linux | Windows |
|---|---|---|
| Sound output (to the radio) | **RadioFoundry TX**, or the ALSA device `radiofoundry` | the first device that Status names, usually "CABLE Input" |
| Sound input (from the radio) | **RadioFoundry RX**, or the ALSA device `radiofoundry` | the second one, usually "CABLE Output" |
| PTT / rig / CAT | **Hamlib NET rigctl** (model 2), address **`127.0.0.1:4532`** | the same |

### What is Hamlib NET rigctl, and what do I install?

Hamlib is a library with which programs control radios: PTT, frequency and mode. "NET rigctl" is its model number 2: a
radio that is reached over the network instead of a serial cable. **rfsound is that radio**: it listens on this computer at
`127.0.0.1`, port `4532`, and passes PTT on to your radio.

So on a fresh Linux:

- **Install nothing extra for it.** Installing Direwolf or QSSTV with `apt` brings the Hamlib library along.
- **Don't start `rigctld`.** Many instructions on the internet tell you to: that is for radios on a serial cable. Here it
  would take port 4532 away from rfsound.
- **Choose no serial port and no speed.** Where a program insists on a "serial port" or "device", write `127.0.0.1:4532`
  there.
- **Don't use the radio's own address** (12.x.y.z, port 4532). It answers too, but transmits its microphone instead of
  your program's sound.

### Check PTT once, before setting up a program

Connect a dummy load. `rfsound status` must show the sound card "ready", your radio, and an FM channel. Then:

```sh
sudo apt install libhamlib-utils            # only for this check: it has the rigctl command
rigctl -m 2 -r 127.0.0.1:4532 f             # shows the frequency in Hz, for example 144637500
rigctl -m 2 -r 127.0.0.1:4532 T 1 t T 0     # transmits for a moment, and shows 1
rfsound tone                                # transmits a 1 kHz tone for 3 seconds
```

If the first `rigctl` line shows your frequency, every program with Hamlib will work with the same address.

| Message | Cause |
|---|---|
| `Connection refused`, `IO error` | rfsound isn't running: `systemctl --user start rfsound`. Or another port is set |
| rfsound says "Another rigctld?" | something else has port 4532: `pkill rigctld`, or set another `rigctl_port` (below) |
| `rejected` with `T 1` | rfsound has no radio or no sound card yet: `rfsound status` tells which |
| PTT works, but the radio doesn't transmit | the channel is receive-only, or the radio is in hotspot mode |

### Direwolf (packet, APRS)

```sh
sudo apt install direwolf
nano ~/direwolf.conf
```

Write this into the file, with your own callsign:

```
ADEVICE radiofoundry
ARATE 48000
CHANNEL 0
MYCALL N0CALL
MODEM 1200
PTT RIG 2 127.0.0.1:4532
TXDELAY 180
```

In the `PTT` line `RIG` means Hamlib, `2` is NET rigctl, then comes the address. `TXDELAY 180` sends 1.8 s of lead-in:
the radio's firmware makes clicks at the start of a transmission, and about one packet in six is lost without it. On a
busy channel, such as the APRS frequency, a shorter one is kinder to the others: `TXDELAY 30` is usual. Save with
Ctrl-O, leave with Ctrl-X, and start it with `direwolf -c ~/direwolf.conf`. Stations it hears appear in the terminal. It
transmits only when another program sends something through it, or when you add a beacon (`PBEACON`).

On the radio set the **squelch to 0** for packet: otherwise it opens too late and cuts packets. On the APRS frequency also
turn off **APRS > Mute APRS audio**, or the radio sends silence.

### QSSTV (pictures)

```sh
sudo apt install qsstv
```

Start it and open **Options > Configuration**. Change only these settings:

| Tab | Setting | Value |
|---|---|---|
| Sound | Audio Interface | **ALSA** (not PulseAudio) |
| Sound | Input Audio Device, Output Audio Device | `radiofoundry -- RadioFoundry radio`, in both |
| CAT | Enable Hamlib Cat Interface | tick it |
| CAT | Radio Model | `2 Hamlib,NET rigctl`. The list is sorted by maker: look under H |
| CAT | Serial Port/Host | delete `/dev/ttyS0` and write `127.0.0.1:4532` |
| CAT | PTT Control via | **CAT (Voice port)** |
| CAT | Enable PTT serial Interface, Enable XMLRPC Interface | leave both off |

Baud rate, parity and the other serial settings don't matter here. Press OK, close QSSTV and start it again. At the bottom
it now shows your radio's frequency instead of "No Rig": Hamlib works.

On the Receive tab turn on **Auto Slant**: some radios' audio clock is a little off, and pictures lean without it.

### Other programs

Look for "Rig control", "CAT" or "Hamlib" in their settings, and use the values from the table at the top. We haven't
tried these, so their labels may differ:

- **fldigi**: Configure > Rig control > Hamlib: tick "Use Hamlib", rig "Hamlib NET rigctl", device `127.0.0.1:4532`,
  "PTT via Hamlib command", Initialize. Sound: PulseAudio, then choose the devices in `pavucontrol`.
- **WSJT-X, JS8Call**: Settings > Radio: rig "Hamlib NET rigctl", network server `127.0.0.1:4532`, PTT method CAT, mode
  None, split None; press Test CAT. Audio: the two RadioFoundry devices.

**Without Hamlib (VOX)**: a program that can't use Hamlib can transmit by sound alone: set `vox = yes` (below). Every sound
played to RadioFoundry TX is then transmitted, so never make it the default output.

### Settings of rfsound

Nothing has to be set for one radio. To change something:

```sh
rfsound config                              # creates the settings file if there is none, and names it
nano ~/.config/rfsound/rfsound.conf         # remove the # before a line to change it
systemctl --user restart rfsound
```

If you change `rigctl_port`, write the new port instead of 4532 in every program.

**Two radios** (Linux): give each its own DMR ID, and a settings file with `address`, `name` and `rigctl_port`. Then
run `rfsound -c FILE run` for the second one. Its devices are called RadioFoundry *name* TX and RX.

## Limits

- **FM channels only.** DMR's voice codec destroys data and picture signals.
- **1200 baud packet, not 9600**: the audio is 8 kHz, voice bandwidth.
- **3 minutes per transmission**, the radio's own limit. The longest SSTV modes (PD240, PD290) don't fit.
- The firmware needs audio linking (USRP) with FM. It is in the standard build of the MD-9600, MD-UV380 and DM-1701.
  The MD-380 has it for DMR only. Radios on a serial cable (DM-32UV, DM-1801 Pro, DB25-D PRO, GD-88) send compressed
  audio, which rfsound doesn't support yet.
- The transmit level is measured on the MD-9600 V4A/V5, RT3S and DM-1701 only. On other radios compare with a second
  receiver, and set `tx_gain_db` (`rfsound config`). Start low: too loud is distorted by the radio's limiter.
- The radio's rig control can't leave a P25, NXDN or YSF channel: choose FM on the radio. `rfsound status` shows the mode.
- On some radios the received level follows the volume knob.
- **Clicks in the first 1.8 seconds of each transmission**: a bug in the radio's firmware, on all three radios we
  measured. Packets need a longer lead-in (`TXDELAY` above), and an SSTV picture can show a mark in its first lines.
- A computer at full load can put short breaks into the sound: don't compile or render while you send a picture.
- One program at a time can use the radio's audio: stop AllStarLink or DVSwitch on the same radio first.

> In network mode the radio sends packets for other 12.x, 13.x and 225.x addresses out on the air as DMR data. Keep it on
> a channel you may transmit on, with an antenna or a dummy load. rfsound sends only to the radio's own address.

## Status

| Checked | How |
|---|---|
| Transmit on an MD-9600 (V4A/V5), measured with an RTL-SDR | 40 of 40 packets at 1200 baud and a Direwolf beacon decoded. Linear up to full scale: 1 kHz gives 2.1 kHz deviation, signal to noise and distortion 28 dB. A 60 s tone keeps its timing within 0.004 ms (SSTV) |
| RT3S (MD-UV380 firmware): packets, transmit level | measured: full scale is 3 kHz deviation. 20 of 20 packets to an MD-9600 and back, and an AX.25 connection between two Direwolf |
| DM-1701: packets, transmit level | full scale is 2.9 kHz deviation. 20 of 20 packets to an MD-9600 and back, and an AX.25 connection |
| Single packets between the three radios, each with its own PTT | with 1.8 s of lead-in: 100 of 100. With 0.3 s: 66 of 80, because of the clicks |
| rfsound killed while transmitting | the MD-9600 stopped within 0.8 s |
| Windows: VB-CABLE, Hamlib PTT, Direwolf, installer | tested on a Windows runner with a simulated radio. Not yet with a real one, nor with two cables |
| Receive on an MD-9600 | APRS off the air for 7 minutes: 52 packets, an RTL-SDR with a better antenna had 57 |
| Direwolf 1.6 and 1.7, both ways | against a simulated radio, on PipeWire (Ubuntu 24.04) and PulseAudio (Debian 12 and 13, Ubuntu 22.04 and 24.04) |
| The package's service start at login | not yet |
| QSSTV 9.5.8, both ways | Robot 36 and Martin 1 sent by an MD-9600 and received with an RTL-SDR; received from a simulated radio |
| Radios on a serial cable | not planned for now |

## Development

**What we learned about the radio, audio and testing is in [AGENTS.md](AGENTS.md) and [docs](docs/).**

Python 3.9 or later, standard library only.

```sh
python3 -m rfsound -v run          # from the source tree (stop the service first)
python3 -m pytest                  # simulated radio and sound card
python3 tests/e2e_direwolf.py      # real sound server and Direwolf, simulated radio; transmits nothing
python3 tests/onair_sdr.py levels sstv packet    # TRANSMITS: measures the signal with an RTL-SDR
packaging/build-deb.sh             # dist/*.deb
```

| File | Content |
|---|---|
| `usrp.py` | the USRP frame; the receive buffer |
| `radio.py` | finding the radio, its status |
| `audio_pulse.py` | the virtual sound card on PulseAudio and PipeWire |
| `bridge.py` | PTT, the 20 ms clock, the link |
| `rigserver.py` | the Hamlib server |

Safety: the radio stops when a program releases PTT, disconnects, or transmits longer than `timeout_s`; when rfsound
stops sending for 0.3 s, the firmware stops by itself.
