# RadioFoundry sound card

Use a radio with [RadioFoundry](https://radiofoundry.org) firmware as a sound card on Linux and Windows: Direwolf, QSSTV and other
programs receive and transmit through it with nothing but the USB cable.

```
Direwolf, QSSTV ... <-> virtual sound card <-> rfsound <-> USRP over USB <-> radio
        '-- PTT (Hamlib NET rigctl) -------------'
```

## Install

Debian 12 or later, Ubuntu 22.04 or later:

```sh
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

On Windows take the two device names from the status instead.

| Setting | Value |
|---|---|
| Sound output (to the radio) | **RadioFoundry TX**, or the ALSA device `radiofoundry` |
| Sound input (from the radio) | **RadioFoundry RX**, or the ALSA device `radiofoundry` |
| PTT / rig | **Hamlib NET rigctl** (model 2), address `127.0.0.1:4532` |

Use this address, not the radio's own port 4532: the radio's would transmit its microphone.

**Direwolf** (`direwolf.conf`):

```
ADEVICE radiofoundry
ARATE 48000
CHANNEL 0
MODEM 1200
PTT RIG 2 127.0.0.1:4532
```

For packet set the radio's **squelch to 0**: it opens too late and cuts packets. On the APRS frequency also turn off
**APRS > Mute APRS audio** on the radio, or it sends silence.

**QSSTV**: Options > Configuration. Sound: ALSA, both devices `radiofoundry -- RadioFoundry radio`. CAT: enable it, radio
model `2 Hamlib,NET rigctl`, serial port `127.0.0.1:4532`, PTT by CAT. The radio's frequency then shows at the bottom.

Turn on **Auto Slant** for receiving: some radios' audio clock is a little off, and pictures lean without it.

**Two radios** (Linux): give each its own DMR ID, and a settings file with `address`, `name` and `rigctl_port`. Then
run `rfsound -c FILE run` for the second one. Its devices are called RadioFoundry *name* TX and RX.

**Programs without Hamlib**: `rfsound config` creates and names the settings file. Set `vox = yes` there and restart
with `systemctl --user restart rfsound`. Every sound played to RadioFoundry TX is then transmitted, so never make it
the default output.

`rfsound tone` transmits a 1 kHz test tone for 3 seconds.

## Limits

- **FM channels only.** DMR's voice codec destroys data and picture signals.
- **1200 baud packet, not 9600**: the audio is 8 kHz, voice bandwidth.
- **3 minutes per transmission**, the radio's own limit. The longest SSTV modes (PD240, PD290) don't fit.
- The firmware needs audio linking (USRP) with FM. It is in the standard build of the MD-9600, MD-UV380 and DM-1701.
  The MD-380 has it for DMR only. Radios on a serial cable (DM-32UV, DM-1801 Pro, DB25-D PRO, GD-88) send compressed
  audio, which rfsound doesn't support yet.
- The transmit level is measured on the MD-9600 V4A/V5 and the RT3S only. On other radios compare with a second receiver, and set
  `tx_gain_db` (`rfsound config`). Start low: too loud is distorted by the radio's limiter.
- The radio's rig control can't leave a P25, NXDN or YSF channel: choose FM on the radio. `rfsound status` shows the mode.
- On some radios the received level follows the volume knob.
- One program at a time can use the radio's audio: stop AllStarLink or DVSwitch on the same radio first.

> In network mode the radio sends packets for other 12.x, 13.x and 225.x addresses out on the air as DMR data. Keep it on
> a channel you may transmit on, with an antenna or a dummy load. rfsound sends only to the radio's own address.

## Status

| Checked | How |
|---|---|
| Transmit on an MD-9600 (V4A/V5), measured with an RTL-SDR | 40 of 40 packets at 1200 baud and a Direwolf beacon decoded. Linear up to full scale: 1 kHz gives 2.1 kHz deviation, signal to noise and distortion 28 dB. A 60 s tone keeps its timing within 0.004 ms (SSTV) |
| RT3S (MD-UV380 firmware): packets, transmit level | measured: full scale is 3 kHz deviation. 20 of 20 packets to an MD-9600 and back, and an AX.25 connection between two Direwolf |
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
