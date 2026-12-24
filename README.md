# RadioFoundry sound card

Use a radio with [RadioFoundry](https://radiofoundry.org) firmware as a sound card on Linux and Windows: Direwolf, QSSTV
and other programs receive and transmit through it with nothing but the USB cable.

```
Direwolf, QSSTV ... <-> virtual sound card <-> rfsound <-> USRP over USB <-> radio
        '-- PTT (Hamlib NET rigctl) -------------'
```

**Tested on the air** with an MD-9600, an RT3S and a DM-1701: packet, AX.25 connections and SSTV pictures between real
radios. [What was tested, and what wasn't](#what-was-tested).

## Install

Download the file for your system from the
[latest release](https://github.com/Tobias0110/radiofoundry-soundcard/releases/latest): `.deb` for Linux, `.exe` for Windows.

### Debian 12 or later, Ubuntu 22.04 or later

```sh
cd ~/Downloads                      # the folder with the .deb file
sudo apt install ./radiofoundry-soundcard_0.1.1_all.deb
```

It starts by itself, now and at every login; after a restart version 0.1.1 may need 15 seconds. The radio can be connected
before or later. On it choose **Tools > USB network** ("Switch USB to network") and an **FM channel**. Then check:

```sh
rfsound status
```

Without a desktop session (a Raspberry Pi in the attic): `sudo loginctl enable-linger $USER`.

### Windows 10 and 11

To receive **and** transmit you need two virtual audio cables, one for each direction. Both are donationware by VB-Audio.

1. Install **VB-CABLE** and **HiFi-CABLE** from <https://vb-audio.com/Cable/>, and restart.
2. In Windows' sound settings choose your **speakers** as the default output again. Otherwise every system sound goes to
   the radio.
3. **Set HiFi-CABLE to 48000 Hz, at both ends.** In our test one end was at 44100 Hz after installing: the received
   sound was full of clicks, and nothing was decoded. 44100 Hz at both ends clicks too.
   - Press Windows+R, type `mmsys.cpl`, Enter.
   - **Playback** tab: double-click *Hi-Fi Cable Input*, **Advanced > Default Format > 24 bit, 48000 Hz**, OK.
   - **Recording** tab: the same with *Hi-Fi Cable Output*.
4. Run `radiofoundry-soundcard_0.1.1_setup.exe`. It isn't signed: "More info", then "Run anyway". It starts with
   Windows.
5. On the radio choose **Tools > USB network** and an FM channel.
6. Start menu > RadioFoundry sound card > **Status** should say:

   ```
   Sound card  ready
   Your program plays to     CABLE Input (VB-Audio Virtual C
   Your program records from Hi-Fi Cable Output (VB-Audio Hi
   ```

   It also shows a warning as long as one end of HiFi-CABLE has the wrong rate.

If the sound card stays "not available", allow desktop apps to use the microphone in Windows' privacy settings.

Then set up your program: [Direwolf on Windows](#direwolf-on-windows). Step by step, with what to check:
[docs/windows-test.md](docs/windows-test.md).

**With VB-CABLE alone** you can receive, and transmit with programs that switch the radio by Hamlib. Direwolf for Windows
can't do that. The input is then *CABLE Output* instead of *Hi-Fi Cable Output*.

## Set up your program

Every program needs three settings: where to play, where to record, and how to switch the radio to transmit (PTT).

| Setting in your program | Linux | Windows, with both cables |
|---|---|---|
| Sound output (transmit) | **RadioFoundry TX**, or the ALSA device `radiofoundry` | **CABLE Input** (VB-CABLE) |
| Sound input (receive) | **RadioFoundry RX**, or the ALSA device `radiofoundry` | **Hi-Fi Cable Output** (HiFi-CABLE) |
| PTT / rig / CAT | **Hamlib NET rigctl** (model 2), address **`127.0.0.1:4532`** | the same; for Direwolf none, it uses [VOX](#direwolf-on-windows) |

On Windows the names look the wrong way round: you play *into* a cable's Input, and record what comes *out* of its
Output. *CABLE Output* and *Hi-Fi Cable Input* are the ends that rfsound uses itself: don't choose them. If your devices
have other names, `rfsound status` (Status in the Start menu) shows the right two.

### What is Hamlib NET rigctl, and what do I install?

Hamlib is a library with which programs control radios: PTT, frequency and mode. "NET rigctl" is its model number 2: a
radio that is reached over the network instead of a serial cable. **rfsound is that radio**: it listens on this computer
at `127.0.0.1`, port `4532`, and passes PTT on to your radio.

So on a fresh Linux:

- **Install nothing extra for it.** Installing Direwolf or QSSTV with `apt` brings the Hamlib library along.
- **Don't start `rigctld`.** Many instructions on the internet tell you to: that is for radios on a serial cable. Here
  it would take port 4532 away from rfsound.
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
| PTT works, but the radio transmits silence | close your program and start it again: it loses the sound card when rfsound is restarted or updated. On Linux with version 0.1.1 also `systemctl --user restart rfsound` before that |
| PTT works, but the radio doesn't transmit | the channel is receive-only, or the radio is in hotspot mode |

### Direwolf on Linux (packet, APRS)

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

In the `PTT` line `RIG` means Hamlib, `2` is NET rigctl, then comes the address. Save with Ctrl-O, leave with Ctrl-X,
and start it with `direwolf -c ~/direwolf.conf`. Stations it hears appear in the terminal. It transmits only when
another program sends something through it, or when you add a beacon (`PBEACON`).

> **Packet is slower than you may be used to.** `TXDELAY 180` sends 1.8 s of lead-in before *every* transmission, also
> before each acknowledgement; 0.3 s is usual. A short packet is then on the air for about 2.5 s instead of 1 s.
>
> The reason is a bug in the radio's firmware: it makes clicks in the first 1.8 s of a transmission, and they can destroy a
> packet. Choose by what you do:
>
> | Setting | Good for | In our tests |
> |---|---|---|
> | `TXDELAY 180` | single packets that nobody acknowledges | 100 of 100 packets arrived |
> | `TXDELAY 40` | connections (BBS, Winlink), where lost packets are repeated; busy channels such as APRS | 7 connections worked, all text arrived. Of single packets with a 0.3 s lead-in only 66 of 80 arrived |
>
> **`FIX_BITS 1`** in the configuration of the *receiving* station lets Direwolf repair one wrong bit. It is off if not set. With it,
> 157 of 160 packets with a short lead-in were decoded instead of 134.

On the radio set the **squelch to 0** for packet: otherwise it opens too late and cuts packets. On the APRS frequency
also turn off **APRS > Mute APRS audio**, or the radio sends silence.

### Direwolf on Windows

Direwolf for Windows has no Hamlib, so it switches the radio by sound (VOX). This needs both cables.

1. Start menu > RadioFoundry sound card > **Settings** opens the settings in Notepad. Remove the `#` before `vox` and
   write `vox = yes`. Save, then **Stop** and **Start** in the Start menu. Status now shows "and VOX".
2. Download `direwolf-1.8.1-..._x86_64.zip` from <https://github.com/wb2osz/direwolf/releases> and unpack it. In its
   folder write a text file `rf.conf`, with your own callsign:

   ```
   ADEVICE "Hi-Fi Cable Output" "CABLE Input"
   ARATE 48000
   CHANNEL 0
   MYCALL N0CALL
   MODEM 1200
   TXDELAY 180
   ```

   In `ADEVICE` the first name is for receiving, the second for transmitting. There is no `PTT` line.
3. Open a command prompt in that folder and start `direwolf -c rf.conf` (in PowerShell `.\direwolf -c rf.conf`).

What is said above about `TXDELAY`, `FIX_BITS`, the squelch and *Mute APRS audio* is true here too. With VOX, **every sound
played to CABLE Input is transmitted**, so it must never be Windows' default output.

### QSSTV on Linux (pictures)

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

Baud rate, parity and the other serial settings don't matter here. Press OK, close QSSTV and start it again. At the
bottom it now shows your radio's frequency instead of "No Rig": Hamlib works.

On the Receive tab turn on **Auto Slant**: some radios' audio clock is a little off, and pictures lean without it.

### Other programs

Look for "Rig control", "CAT" or "Hamlib" in their settings, and use the values from the table at the top. We haven't
tried these, so their labels may differ:

- **fldigi**: Configure > Rig control > Hamlib: tick "Use Hamlib", rig "Hamlib NET rigctl", device `127.0.0.1:4532`,
  "PTT via Hamlib command", Initialize. Sound: PulseAudio, then choose the devices in `pavucontrol`.
- **WSJT-X, JS8Call**: Settings > Radio: rig "Hamlib NET rigctl", network server `127.0.0.1:4532`, PTT method CAT, mode
  None, split None; press Test CAT. Audio: the two RadioFoundry devices.

**Without Hamlib (VOX)**: a program that can't use Hamlib can transmit by sound alone: set `vox = yes` (below). Every
sound played to RadioFoundry TX (Windows: CABLE Input) is then transmitted, so never make it the default output.

### Settings of rfsound

Nothing has to be set for one radio. To change something:

```sh
rfsound config                              # creates the settings file if there is none, and names it
nano ~/.config/rfsound/rfsound.conf         # remove the # before a line to change it
systemctl --user restart rfsound
```

On Windows: Start menu > RadioFoundry sound card > **Settings**, then Stop and Start.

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
- The radio's rig control can't leave a P25, NXDN or YSF channel: choose FM on the radio. `rfsound status` shows the
  mode.
- On some radios the received level follows the volume knob.
- **Clicks in the first 1.8 seconds of each transmission**: a bug in the radio's firmware, on all three radios we
measured. Single packets need a longer lead-in ([above](#direwolf-on-linux-packet-aprs)), and an SSTV picture can show a mark in
its first lines.
- A computer at full load can put short breaks into the sound: don't compile or render while you send a picture.
- One program at a time can use the radio's audio: stop AllStarLink or DVSwitch on the same radio first.

> In network mode the radio sends packets for other 12.x, 13.x and 225.x addresses out on the air as DMR data. Keep it on
> a channel you may transmit on, with an antenna or a dummy load. rfsound sends only to the radio's own address.

## What was tested

### Between real radios

An MD-9600 (V4A/V5), a Retevis RT3S and a Baofeng DM-1701, each with its own rfsound on one Linux PC, on dummy loads
side by side, 2 m FM, 25 kHz. The sound took the same way as yours: program, sound card, USB, radio, air, and back.

| Test | MD-9600 to RT3S | RT3S to MD-9600 | MD-9600 to DM-1701 | DM-1701 to MD-9600 |
|---|---|---|---|---|
| 20 packets in one transmission, 1200 baud | 20 of 20 | 20 of 20 | 60 of 60 (3 runs) | 58 of 60 (3 runs) |
| Single packets, 1.8 s lead-in | 20 of 20 | 40 of 40 | 20 of 20 | 20 of 20 |
| Single packets, 0 or 0.3 s lead-in | 34 of 40 | 34 of 40 | 34 of 40 | 32 of 40 |
| Direwolf to Direwolf, AX.25 connection, 708 bytes | 7.6 s, complete | 7.6 s, complete | 7.6 s, complete (6 runs) | 7.6 s, complete (6 runs) |
| 40 s tone, timing (matters for SSTV) | within 0.003 ms | within 0.003 ms | within 0.002 ms | within 0.003 ms |

Nearly all losses come from the firmware's clicks at the start of a transmission: all but 3 of the 26 lost single packets
had just one wrong bit.

**SSTV**: QSSTV sent a Robot 36 and a Martin 1 through the MD-9600, received complete with an RTL-SDR. A Martin 1 from
the MD-9600 came through the RT3S into QSSTV complete, with a speck in one line.

**Receiving APRS off the air**: in 7 minutes the MD-9600 gave 52 packets, an RTL-SDR with a better antenna 57.

**Transmit level**, measured with an RTL-SDR: full scale is 2.1 kHz deviation on the MD-9600, 3.0 kHz on the RT3S,
2.9 kHz on the DM-1701, without distortion by the limiter (signal to noise and distortion 27 to 28 dB).

**Safety**: with rfsound killed while transmitting, the MD-9600 stopped within 0.8 s.

### The Linux package on a desktop PC

Version 0.1.1 on Ubuntu 24.04 (PipeWire), with an MD-9600: after a restart it starts by itself, also without the radio, and
finds the radio when it is connected later.

### On Windows with a real radio

Windows 10 (22H2), an MD-9600 and Direwolf 1.8.1, tried by hand:

| Test | Result |
|---|---|
| Radio found over USB, channel shown, test tone | works |
| Receiving APRS off the air, VB-CABLE alone | works |
| Receiving APRS off the air, HiFi-CABLE as second cable | works with both ends at 48000 Hz; clicks with one end (the default) or both at 44100 Hz |
| Warning about HiFi-CABLE's rate, Settings in the Start menu, installing over an older version | works |
| Sending an APRS beacon by VOX, two cables | works, decoded by a distant receiver |

### With a simulated radio

| System | What |
|---|---|
| Debian 12 and 13, Ubuntu 22.04 and 24.04 | the package installs and removes cleanly; Direwolf sends and receives (PulseAudio; on Ubuntu 24.04 PipeWire too) |
| Windows (GitHub's virtual machine), at each change | the installer, VB-CABLE, Hamlib PTT, Direwolf |

### Not tested yet

- Windows 11 with a real radio; radios other than the MD-9600 on Windows; SSTV and Hamlib PTT on Windows with a real radio
- RadioFoundry radios other than these three; fldigi, WSJT-X, JS8Call

How it was measured, and all results: [docs/testing.md](docs/testing.md). The tests are in [tests](tests/), so you can
repeat them with your own radios. **Reports from other radios are welcome** as an issue.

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
