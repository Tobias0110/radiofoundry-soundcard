# Testing

| Command | Transmits | Needs | Time |
|---|---|---|---|
| `python3 -m pytest` | no | nothing (rigctl for one test) | 12 s |
| `python3 tests/e2e_direwolf.py` | no | a sound server, Direwolf. Stop rfsound first: the device names are fixed | 30 s |
| `tests/pipewire.sh` | no | docker | 1 min |
| `python tests/e2e_windows.py <direwolf folder> [vox]` | no | Windows, VB-CABLE, the official Direwolf. CI runs both at each push | 35 s |
| `tests/containers.sh` | no | docker | 2 min |
| `python3 tests/two_radios.py A.conf B.conf packets singles connect clock` | **yes** | two radios that hear each other, two rfsound, Direwolf | 5 min |
| `python3 tests/onair_sdr.py levels sstv packet clicks` | **yes** | rfsound running, the radio, RTL-SDR, numpy, scipy | 2 min |

## Test environments

What needs no radio runs on virtual systems, so that nothing is installed on the owner's PC and nothing can transmit.

| Environment | How | Covers | Doesn't cover |
|---|---|---|---|
| Desktop with PipeWire | `python3 tests/e2e_direwolf.py` | PipeWire's PulseAudio server | PulseAudio itself |
| Clean Debian 12, 13, Ubuntu 22.04, 24.04 | `tests/containers.sh`: docker, all at once | installing and removing the .deb, its dependencies, **PulseAudio**, old Python and Direwolf versions | the user service, a desktop: by hand, below |
| Clean Debian 12, 13, Ubuntu 24.04 | `tests/pipewire.sh`: docker, all at once | **PipeWire's session manager**: our streams on the right devices, also when the device comes late | other programs |
| Windows | GitHub's `windows-latest` virtual machine, at each push: `.github/workflows/ci.yml` | Windows' sound with the real VB-CABLE, the official Direwolf, building, installing, running and removing the setup | a real radio, two cables, restarts: by hand with [windows-test.md](windows-test.md) |
| QSSTV | `tests/qsstv/run.sh`: docker, a virtual screen, clicks with xdotool | a program with a window; the desktop and the owner's settings stay out of it | |

How it fits together:

- **The simulated radio** (`FakeRadio` in `tests/fakes.py`) is what makes this possible. It speaks USRP and answers
  `/status` on 127.0.0.1, records what "it transmits", and can play that back as received audio. So one program can hear
  its own packets without anything on the air.
- **Containers**: `pulseaudio --start --exit-idle-time=-1` as a normal user with an `XDG_RUNTIME_DIR` of its own is a
  complete sound server without hardware; null sinks need none.
- **Windows**: the action `LABSN/sound-ci-helpers` installs VB-CABLE without a click. The runner also needs microphone
  access in the registry (step "Allow recording"), or recording fails with error 1. To try something on Windows without
  having it: push a branch, read the log with `gh run view <run> --log`. A round takes 2 minutes. Private repositories
  pay double minutes for Windows.
- **QSSTV** in the container uses the PC's sound server through its socket, and rfsound's Hamlib port through
  `--network host`. So it can also work with the real radio, and then its transmit button **transmits**.
- **Run all of them after a change to the sound card.** Each found bugs that the others didn't show: three only with
  PulseAudio, a Direwolf that stayed keyed in all four containers, the changed device name and the timing on Windows, the
  silent right channel only with QSSTV.

## Results so far

| Date | What | Result |
|---|---|---|
| 2026-12-23 | end to end, simulated radio: PipeWire on Ubuntu 24.04; PulseAudio on Debian 12 and 13, Ubuntu 22.04 and 24.04 | both directions without a break, Direwolf decodes itself, no block lost |
| 2026-12-23 | MD-9600 V4A/V5 on a dummy load, RTL-SDR beside it, 2 m | 40 of 40 packets, a Direwolf beacon, 60 s of tone; levels in [radio.md](radio.md#transmit-level) |
| 2026-12-23 | Windows 10, MD-9600, by hand: tone, APRS receive with one and with two cables, APRS beacon by VOX | all work, after HiFi-CABLE's output was set to 48000 Hz like its input. Two beacons, each 1.7 s on the air; a distant web receiver decoded the beacon. In one status 4 of about 540 frames lost, 0 underruns; in another 0 of 313 |
| 2026-12-23 | Windows 10, MD-9600, by hand, the build after 0.1.0 installed over 0.1.0 | HiFi-CABLE's output at 44100 Hz: warning in Status; at 48000 Hz: gone, rfsound not restarted. Settings is in the Start menu. 5 of about 12700 frames lost, none of them in the last 9400; 1 underrun |
| 2026-12-24 | the 0.1.1 package on a desktop PC, Ubuntu 24.04 (GNOME, PipeWire), restarted without the radio | starts by itself, waits, and connects when the MD-9600 is plugged in. The journal showed three failed starts in the first 15 s: the login screen's rfsound had the Hamlib port ([audio.md](audio.md#the-login-screen)) |
| 2026-12-24 | the same with the code of 0.1.2 | ready 1 s after the login. PipeWire moved the recorder to the PC's speakers, rfsound noticed and corrected it ([audio.md](audio.md#connected-to-the-wrong-device)). Then the radio was plugged in, and QSSTV transmitted with sound |
| 2026-12-23 | MD-9600 receiving APRS off the air, squelch 0, 7 minutes, against an RTL-SDR with a better antenna | 52 packets from the radio's sound card, 57 from the SDR, all 52 among them. Direwolf live on the card: 55 |
| 2026-12-23 | QSSTV 9.5.8 (Ubuntu 24.04's) with Hamlib PTT, MD-9600 on a dummy load, RTL-SDR | Robot 36 and Martin 1 (119 s): complete pictures, no frame missing, deviation 850 Hz. The grey ramp is within 5 Hz of the ideal |
| 2026-12-23 | the received Martin 1 from a simulated radio into QSSTV | complete, mode recognized. It leaned by 33 ppm, the RTL-SDR's clock error in the recording; with that taken out, 2 ppm |
| 2026-12-23 | RT3S and MD-9600 on dummy loads, FM 25 kHz, `two_radios.py` | 20 of 20 packets each way. AX.25 connection between two Direwolf: 708 bytes each way in 7.6 s each, complete, `TXDELAY 40` |
| 2026-12-23 | the same radios, steady tone | MD-9600 to RT3S -2.6 ppm, RT3S to MD-9600 -41 ppm, both within 0.003 ms of a straight line |
| 2026-12-23 | Martin 1 from the MD-9600, received by the RT3S and QSSTV | complete. One lost frame shows as a speck in one line, nothing is shifted |
| 2026-12-23 | DM-1701 and MD-9600, `two_radios.py` | 20 of 20 packets each way, AX.25 708 bytes each way, 0 REJ. DM-1701 to MD-9600 -51 ppm, back -3 ppm, within 0.002 ms. The first run lost a packet and failed the clock test: that found the jump at the start of a transmission |
| 2026-12-23 | 10 transmissions each from MD-9600, RT3S and DM-1701, the radio's `slip.repeats` before and after | samples repeated in 3 of 30, with `EARLY_TICK` in 0 of 30 |
| 2026-12-23 | 20 single packets for each direction and lead-in, `two_radios.py singles` | 0 or 300 ms of lead-in: 15 to 17 of 20 in all 8 runs. 1.8 s: 100 of 100 in 5 runs |
| 2026-12-23 | 20 s of tone sent on a PC with 4 cores, idle and with 4 or 16 processes that only use CPU | idle: no break. Loaded: 2 to 6 breaks, see [audio.md](audio.md#a-busy-computer) |
| 2026-12-23 | 5 more AX.25 connections, DM-1701 and MD-9600, `TXDELAY 40` | all complete, 7.6 s for each text; 74 of 75 frames heard |
| 2026-12-23 | frames lost with and without HTTP requests, three radios | [radio.md](radio.md#receiving) |
| 2026-12-23 | the README's Hamlib steps in fresh Debian 12 and Ubuntu 24.04 containers; QSSTV with an empty home | `rigctl` shows the frequency and keys; QSSTV shows it after a restart, not right after OK |

## Judging SSTV

- The `sstv` decoder from GitHub (colaclanth) sets each line by its sync: **it hides a slant**. It also makes two false
  steps in Robot 36's greys. Decode a computer-made picture (`pysstv`) before blaming the radio.
- A recording made with an RTL-SDR has that receiver's clock error (31 ppm here), and the picture leans by it. Resample
  the recording by the carrier's error first. QSSTV itself doesn't correct it unless Auto Slant is on.

- Programs disagree about the modes: `pysstv`'s Martin 1 is 60 ppm shorter than QSSTV's. Its picture leaned by 58 ppm in
  QSSTV although the path was right to 2 ppm. Compare pictures from the same program, or use the steady tone.

## Two radios

Two radios on dummy loads beside each other hear each other well (-101 dBm, no noise, with 250 mW). Lowest power is enough.

1. **Each needs its own DMR ID.** With the same ID they have the same address, and Linux talks to one of them only
   ([radio.md](radio.md#addresses)).
2. A settings file for each: `[radio] address`, `[audio] name`, `[ptt] rigctl_port`. Start `rfsound -c FILE run` twice.
3. Both on the same FM channel, then `tests/two_radios.py`.

This is the most complete test there is: both directions through real radios, and with `connect` the change between sending and
receiving, which nothing else covers.

## Comparing receive with an SDR

Record both at once: `parec --device=rfsound_rx --raw --format=s16le --rate=8000 --channels=1` and `rtl_fm -M fm -f 144800000
-s 24000 -g 40 -p <ppm>`. Then `atest -P A+` on both and compare the packets' text. This separates "nothing was sent" and
"too weak" from "we lost it". Recordings and logs hold callsigns and positions: keep them out of the repository. To see
whether silence comes from the radio or from us, log the frames in `RxBuffer.push`. Direwolf without a `PTT` line and
without beacons can't transmit.

## RTL-SDR beside a transmitter

- **`rtl_sdr -g 0` is automatic gain, not the lowest.** Next to a 5 W radio on a dummy load it clipped 45 % of the samples;
  so did 20 dB. `-g 0.9` was right. Clipped captures can still decode while every level read from them is wrong:
  `onair_sdr.py` refuses them.
- Cheap receivers are off by tens of ppm (30 here: 4.4 kHz on 2 m, 13 kHz on 70 cm). Measure the offset and shift the
  signal *before* the channel filter. The same error appears in audio timing: a tone 31 ppm off with a carrier 31 ppm
  off means the transmitter is right.
- Tune 60 kHz beside the carrier: the receiver has a DC spike in the middle.
- A channel filter narrower than the signal gives nonsense, not a smaller number. When deviation is unknown, start at a
  low audio level (`--scale 0.1`) and check that it is linear. But take the numbers from 0.25 and up: at a very low level
  `onair_sdr.py` can find the tone's start too early, and the results jump about.

## Judging results

- "PTT works and all frames arrived" says nothing about the signal: the counters were perfect while the audio was deep in
  the limiter, and also while a P25 channel ignored it.
- **A packet that is lost although its recording looks right is a finding, not a decoder's mood.** The first packet of a
  transmission was missing in 2 of 6 early recordings, and again in two of the DM-1701's. Their correlation with good ones was
  above 0.9, so it was put down to `atest`. It was a 2 ms click ([radio.md](radio.md#clicks-at-the-start-of-a-transmission)).
  What showed it: single packets, each with its own PTT; `atest -F 1` (one wrong bit allowed) decoding what `-F 0` doesn't; then
  the received signal minus the sent one, filtered to fit it (least squares), whose peaks stand out.
- **Test the start of a transmission too.** Long transmissions with one PTT, and tests that skip the first half second, hid
  the clicks. A 1 kHz tone hides what repeats every 0.512 s: use an odd frequency such as 1003.7 Hz.
- Stop recorders and players that an aborted test leaves behind, before the next one writes into the same file.
- Don't measure timing by matching packet audio: flags repeat, and the match jumps between them. It showed 500 ppm of
  drift that didn't exist. Use a steady tone and its phase.
- `gen_packets -n` adds noise that grows with each packet, so not all decode even from the file. Give it a text file with
  one packet per line instead.
- Direwolf cuts a config path at about 130 characters: "could not open config file". Use a short or relative path.
- GitHub's runners no longer offer Python 3.9 through setup-python; CI uses the `python:3.9` container.
