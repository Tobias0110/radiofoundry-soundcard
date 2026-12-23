# Testing

| Command | Transmits | Needs | Time |
|---|---|---|---|
| `python3 -m pytest` | no | nothing (rigctl for one test) | 12 s |
| `python3 tests/e2e_direwolf.py` | no | a sound server, Direwolf. Stop rfsound first: the device names are fixed | 30 s |
| `python tests/e2e_windows.py <direwolf folder> [vox]` | no | Windows, VB-CABLE, the official Direwolf. CI runs both at each push | 35 s |
| `python3 tests/onair_sdr.py levels sstv packet` | **yes** | rfsound running, the radio, RTL-SDR, numpy, scipy | 2 min |

The end-to-end test also belongs in clean Debian and Ubuntu containers with PulseAudio: install the .deb, run
`pulseaudio --start --exit-idle-time=-1` as a normal user with its own `XDG_RUNTIME_DIR`, then the test. A desktop with
PipeWire alone missed three bugs ([audio.md](audio.md)). Containers don't cover the user service.

## Results so far

| Date | What | Result |
|---|---|---|
| 2026-12-23 | end to end, simulated radio: PipeWire on Ubuntu 24.04; PulseAudio on Debian 12 and 13, Ubuntu 22.04 and 24.04 | both directions without a break, Direwolf decodes itself, no block lost |
| 2026-12-23 | MD-9600 V4A/V5 on a dummy load, RTL-SDR beside it, 2 m | 40 of 40 packets, a Direwolf beacon, 60 s of tone; levels in [radio.md](radio.md#transmit-level) |
| 2026-12-23 | MD-9600 receiving APRS off the air, squelch 0, 7 minutes, against an RTL-SDR with a better antenna | 52 packets from the radio's sound card, 57 from the SDR, all 52 among them. Direwolf live on the card: 55 |
| 2026-12-23 | QSSTV 9.5.8 (Ubuntu 24.04's) with Hamlib PTT, MD-9600 on a dummy load, RTL-SDR | Robot 36 and Martin 1 (119 s): complete pictures, no frame missing, deviation 850 Hz. The grey ramp is within 5 Hz of the ideal |
| 2026-12-23 | the received Martin 1 from a simulated radio into QSSTV | complete, mode recognized. It leaned by 33 ppm, the RTL-SDR's clock error in the recording; with that taken out, 2 ppm |

## QSSTV without a screen

Run it in a container with Xvfb, xdotool and the host's PulseAudio socket (`--network host`, `PULSE_SERVER`): the desktop
and the owner's settings stay out of it. Settings are in `~/.config/ON4QZ/qsstv_9.0.conf`: `[SOUND] alsaSelected=true`,
`inputAudioDevice=radiofoundry -- RadioFoundry radio`, the same for `outputAudioDevice`; `[radio1] enableCAT=true`,
`radioModel="    2 Hamlib,NET rigctl"`, `serialPort=127.0.0.1:4532`. A model name that doesn't match exactly ends QSSTV
with "Hash collision!!! Fatal error!!".

- The `sstv` decoder from GitHub (colaclanth) sets each line by its sync: **it hides a slant**. It also makes two false
  steps in Robot 36's greys. Decode a computer-made picture (`pysstv`) before blaming the radio.
- A recording made with an RTL-SDR has that receiver's clock error (31 ppm here), and the picture leans by it. Resample
  the recording by the carrier's error first. QSSTV itself doesn't correct it unless Auto Slant is on.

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
  low audio level (`--scale 0.1`) and check that it is linear.

## Judging results

- "PTT works and all frames arrived" says nothing about the signal: the counters were perfect while the audio was deep in
  the limiter, and also while a P25 channel ignored it.
- `atest` without options missed the first packet in 2 of 6 recordings that were identical to good ones (correlation
  1.00, no shift). With `-P A+`, Direwolf 1.7's own default, all decoded. Compare a bad recording with a good one before
  looking for a fault in the transmitter.
- Don't measure timing by matching packet audio: flags repeat, and the match jumps between them. It showed 500 ppm of
  drift that didn't exist. Use a steady tone and its phase.
- `gen_packets -n` adds noise that grows with each packet, so not all decode even from the file. Give it a text file with
  one packet per line instead.
- Direwolf cuts a config path at about 130 characters: "could not open config file". Use a short or relative path.
- GitHub's runners no longer offer Python 3.9 through setup-python; CI uses the `python:3.9` container.
