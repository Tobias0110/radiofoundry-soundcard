# The radio

Firmware facts were read in the RadioFoundry source and docs of December 2026, and marked **measured** where they were
checked on a radio: a TYT MD-9600, board revision V4A/V5, firmware 7cdaf075, unless another is named; a Retevis RT3S
and a Baofeng DM-1701, both firmware 99a4c0ca. The firmware changes quickly: check again.

## Addresses

| | |
|---|---|
| USB ID in network mode | 1fc9:0096, a CDC-NCM network adapter |
| Radio | 12.x.y.z, where x.y.z is the owner's DMR ID (private data!) |
| Computer | 13.x.y.z with the same x.y.z, by DHCP |
| 12.255.255.254 | the radio on this link, whatever its ID. **TCP only**: USRP needs the real address |

- The DHCP routes send all of 12/8, 13/8 and 225/8 to the radio, and it **transmits** packets for foreign addresses as
  DMR data. After unplugging, the same address goes to the default gateway, the internet. So `radio.py` takes the address
  from the USB adapter (sysfs, by USB ID) and drops the link as soon as the adapter is gone.
- **Two radios with the same DMR ID have the same address.** Linux then sends everything to one of them, and rfsound on
  "auto" uses that one. Give each radio its own ID. (A socket bound to the interface with `SO_BINDTODEVICE` reaches a certain
  one, without root: enough for looking, `curl --interface`; not built into rfsound.) With different IDs both work at
  once: choose by `address`; "auto" takes the first.
- Control station mode uses other addresses; finding the radio by the 13 -> 12 rule fails there. `address =` in the
  settings is the way out.

## USRP audio

| | |
|---|---|
| Ports | the radio listens on UDP 34001 and sends to 32001 |
| Frame | 32-byte header of big endian words, 160 samples of 8 kHz 16-bit **little endian** PCM: 352 bytes, 20 ms |
| Receive | frames only while the squelch is open (keyup 1), then one frame with keyup 0. Nothing in between: a sound card must fill the silence itself |
| Transmit | keyup 1 keys the radio; jitter buffer in the radio, see below; keyup 0 ends at once **and discards what is still in that buffer**: send at least 60 ms of silence before it |
| Peer | the last sender of a valid frame; for 60 s, then the USB host. A keyup 0 frame now and then ("hello") claims the audio and keeps a firewall open. It never keys |
| Safety in the radio | unkeys after 300 ms without frames (**measured**: under 0.8 s after `kill -9` of the bridge), and after 180 s; then locked until keyup 0 |

- **The radio's transmit buffer** (`pcm_slip` in its source) starts to play at 480 samples (60 ms). It repeats a sample
  whenever its average is below 400 and drops one above 720. Sent at an even 20 ms, the fill stays where it began, at about
  420: too close. **Measured**: 3 of 30 transmissions had samples repeated in their first seconds, a jump of 0.8 ms in the
  tone, which cost a packet and would bend an SSTV picture. `bridge.EARLY_TICK` sends one frame early, 0.2 s after the
  start: fill 440 to 670, 0 of 30. An additional frame right at the start does nothing: the radio then only starts sooner.
- Radios on a serial cable (DM-32UV, DM-1801 Pro, DB25-D PRO, GD-88) send type 5 frames, IMA ADPCM, 116 bytes
  (RadioFoundry `docs/spec/usrp-adpcm.md`), need a custom build, and must not be asked anything while they transmit.
- On USB radios too, an answer to the host costs a receive audio frame: [below](#receiving). `Bridge.refresh()` therefore
  reads the status only while the link is idle.
- `GET /api/view?section=usrp` has the counters that matter: `usrp.lost`, `usrp.refused`, `slip.underruns`,
  `slip.repeats`, `mux.fm_pulls` (rises while FM audio is taken). They run on from the radio's start: compare before
  and after. An `out_of_order` or two when the bridge restarts is normal, its sequence starts at 0 again.

## Mode: `/status` can be wrong

**Measured:** on a P25 channel `/status` says `"mode":"fm"`. `GET /api/view?section=core` says `p25`. In the source,
`/status` knows fm and dmr only, so NXDN and YSF should do the same. Always use the core view.

- The radio's rigctld answers `RPRT 0` to `M FM 25000` on such a channel and changes nothing: it switches from DMR only.
  `m` always answers FM.
- The VFO keeps a mode of its own. `F <Hz>` moves the radio to the VFO, so the mode can change with the frequency.
- What it looks like on an SDR: a steady carrier with noise-like modulation, about 1.4 kHz rms, no trace of the audio.
- To switch without the keypad: `tools/rfoundry_debug.py --port udp:<radio> radio mode fm` in the RadioFoundry repository
  (**measured**, works in the VFO). Back to a channel: `tools/rfoundry_ws.py --radio <radio> --seconds 1.5
  "select?zone=Z&pos=P"`, with the numbers from `/status`.

## Receiving

**Measured** on the MD-9600 V4A/V5, 2 m, FM 25 kHz.

- **On the APRS frequency the radio may send silence**: frames with keyup 1 and only zeros. The setting *Mute APRS audio*
  (APRS page) closes the audio path in FM, and the USB audio behind it on this board; the radio's own decoder goes on.
  Cause read in `radio_sm.c` `outputs()` and `c6000_md9600.c` `stream_block()` (`fm_wanted`). Turn the setting off, or
  Monitor on. The bridge warns after 10 silent frames, and `rfsound status` shows it.
- **The squelch cuts packets.** At level 1 with weak signals it opened for 0.3 s of a longer packet: nothing decoded,
  while an SDR heard them. With an open squelch (level 0) audio flows all the time and Direwolf finds the packets
  itself. Use 0 for data. With it, `\get_dcd` is always 1, so a program must not wait for a free channel by it.
- `rfoundry_debug.py radio squelch N` takes **steps**, not a level: `radio squelch -- -1` is one down. `radio monitor
  on|off` holds the squelch but doesn't make USRP frames flow by itself: they follow the receive state.
- Level: open squelch noise about 7300 rms, peaks 28600, no clipping. Direwolf shows about 110 and prefers 50:
  `rx_gain_db = -6`. It decodes either way.
- Audio falls 7 dB from 1 to 2.2 kHz (noise measured): a de-emphasized voice response.
- **The radio drops a receive frame for about every answer it sends to the computer** (RadioFoundry #2117, reported there
  for the MD-380). **Measured** on three radios, one of them transmitting for 60 s:

  | Receiving | Frames lost, nothing asked | Frames lost, 59 HTTP requests |
  |---|---|---|
  | RT3S | 0 of 3028 | 59 of 3018 |
  | DM-1701 | 1 of 3027, 0 of 3053 | 59 of 3018, 67 of 3010 |
  | MD-9600 | 0 of 3027 | 70 of 3033 |

  `usrp.send_busy` rises by the same number, and Linux drops none: the radio's USB transmitter
  is busy, and `usrp_net.c` throws the frame away. So ask the radio nothing while receiving, and close its web page.
- **The MD-9600's receive audio runs 41 to 51 ppm slow** (measured against an RT3S, a DM-1701 and the PC). Its transmit side
  and the receive side of the two handhelds are within 3 ppm. Received SSTV pictures lean by that, 10 pixels in a Martin 1:
  QSSTV's Auto Slant corrects it.
- The radio may send its own APRS beacons on that channel, whatever rfsound does. Look at `/api/view?section=aprs`
  (it holds the owner's callsign and position: private) before blaming the bridge for a transmission.

## Rig control

- **The radio's own rigctld (port 4532) transmits the microphone** when it keys. Audio from the computer is transmitted
  only when a USRP frame keys the radio. That is why `rigserver.py` has a server of its own.
- Not every build has rigctld or accepts more than three TCP connections.
- Hamlib's NET rigctl client needs `\chk_vfo`, `\dump_state` and `\get_powerstat` when it connects.

## Transmit level

**Measured** with an RTL-SDR, MD-9600 V4A/V5. "Sample" is the peak in the USRP frame, full scale 32767:

| Channel | 1 kHz deviation per 1000 of sample peak | Limiter bends in at about |
|---|---|---|
| 2 m, 25 kHz | 1.01 kHz | 3.7 kHz |
| 2 m, 12.5 kHz | 0.49 kHz | 1.8 kHz |
| 70 cm, 25 kHz | 0.83 kHz | 3.1 kHz |
| 70 cm, 12.5 kHz | 0.41 kHz | 1.55 kHz |

- The firmware's `fm_tx_nominal_peak` for this radio, 26000, is far too high here: its docs measured about 7 times less
  deviation (70 cm, 12.5 kHz). The radio's mic gain setting has not changed since, so a difference between board
  revisions is likely, **but that is a guess** from one radio. `radio.MEASURED_PEAK` applies to V4A/V5 only.
- Audio in the limiter still decodes as packet at times, so "it decodes" doesn't prove the level.
- Response relative to 1 kHz: 400 Hz -7 dB, 700 Hz -2.5 dB, 1200 Hz +1 dB, 2200 Hz +3 dB, 2700 Hz +2 dB, 3000 Hz 0 dB:
  a weak pre-emphasis, 2 dB between the packet tones.
- **RT3S (firmware name MD-UV380), measured**: the firmware's level is right. Full scale gives 2.97 kHz at 1 kHz on
  2 m, 25 kHz, linear, 28 dB signal to noise and distortion. 400 Hz -6.8 dB, 2200 Hz +2.9 dB, 3000 Hz -1 dB.
- **DM-1701, measured**: the firmware's value, 13800, gives only 1.95 kHz. With 21000 (`radio.MEASURED_PEAK`) full scale
  gives 2.9 kHz at 1 kHz on 2 m, 25 kHz, linear, 27 dB signal to noise and distortion. At a quarter of full scale: 400 Hz
  -6.6 dB, 2200 Hz +2.2 dB, 2700 Hz +0.8 dB, 3000 Hz -2.2 dB.
- Other radios' levels are unmeasured. `tests/onair_sdr.py --scale 0.1 levels` first, then louder.

## Clicks at the start of a transmission

**A firmware bug, measured on MD-9600, RT3S and DM-1701:** in the first 1.8 s after PTT the signal has one to three
clicks, about 2 ms long, 3 to 5 kHz of deviation, exactly 0.512 s apart. The operator hears them on the transmitting
MD-9600's speaker too. Later there are none.

- **Harm**: about 15 % of single packets with a usual lead-in (300 ms) were lost, 26 of 160, in all four
  directions tested. A click makes one bit wrong: all but 3 of them decode when the decoder may correct one bit. In an SSTV
  picture it can hit the header or the first lines.
- **What to do**: 1.8 s of lead-in, `TXDELAY 180` in Direwolf: 100 of 100. The receiving station can set `FIX_BITS 1`,
  which is off by default: 157 of the 160 decoded instead of 134, by live Direwolf 1.7 as by `atest -F 1`.
- **AX.25 connections suffer less** (`TXDELAY 40`): in 5 connections 74 of 75 frames arrived. A click destroys only about one
  packet in eight that it hits; control frames are too short to be hit often; and with several frames in one transmission, only
  the first is within the 1.8 s. The test with single packets is the worst case: each lies completely in that time.
- **Not the cause**, each ruled out by a measurement: rfsound (a bare script that sends USRP frames gives the same; the
  frames we send are clean), the sound server, requests to the radio (150 while transmitting, no click near them), a
  slip in the radio's buffer (counters stay 0, the tone's phase is the same before and after), the other radios (they
  were on another band), several radios on one PC (recordings from before the second one was connected have the same
  clicks, 0.512 s apart), the receivers (an RTL-SDR shows them too), CPU load (they come on an idle PC as well). A USB hub
  is very unlikely: frames that hold only silence click too, and the radio lost none. Not tried without the hub.
- **Only with USRP audio**: keyed by the radio's own rigctld, with its microphone, 5 of 5 transmissions of the MD-9600
  are clean. The 0.512 s run on between transmissions, so they come from a clock that doesn't start with PTT.
- **Where to look (a guess)**: both board families feed USRP audio as PWM into the HR_C6000's MIC_P / MIC_N inputs,
  which nothing else uses (`fm_tx_inject` in `c6000_md9600.c` and `radio_uvf.c`). Something in that input may settle in
  steps.
- Check a new firmware with `tests/onair_sdr.py clicks`. It counts from 2 kHz up: one transmission of the MD-9600 also
  had weak spikes of about 450 Hz every 20 ms from start to end, cause unknown.

## Limits

FM only for data; 8 kHz audio, so 1200 baud and SSTV but not 9600; 180 s per transmission (no PD240, PD290). On HR_C6000
radios such as the DM-1701 the received level follows the volume knob; the MD-9600 takes it before the volume control.
