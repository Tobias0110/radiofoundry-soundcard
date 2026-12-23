# Sound card, timing and PTT

This page is about Linux and what both have in common. Windows: [windows.md](windows.md).

## Devices

| Name | What |
|---|---|
| `rfsound_tx` | null sink, stereo; applications play here, `parec` reads its monitor |
| `rfsound_feed` | null sink, internal; `pacat` plays received audio here |
| `rfsound_rx` | remap source on the feed's monitor: some programs hide monitors, so it gets a name of its own |
| ALSA `radiofoundry` | `packaging/60-rfsound.conf`, through the ALSA pulse plugin; what Direwolf uses |

`pactl`, `parec` and `pacat` work the same on PulseAudio and on PipeWire's PulseAudio server. **Test on both**: each bug
below showed on only one of them.

- `[audio] name` replaces `rfsound` in these names, for a second radio. The ALSA device `radiofoundry` stays with the
  first; `tests/two_radios.py` shows a definition for others.
- Descriptions with spaces need `sink_properties='device.description="..."'` with both kinds of quotes *inside* the
  argument; other forms are cut at the first space.
- The helpers get a session of their own (`start_new_session`), and the service uses `KillMode=mixed`. Otherwise Ctrl-C
  or systemd ends them before rfsound has unkeyed and removed the devices.
- Devices of a killed run stay behind: `open()` removes them first.

## Clocks

The null sinks run on the computer's monotonic clock and so does our 20 ms loop: nothing drifts between them. Only the
radio's clock differs.

- Receive: `RxBuffer` passes samples unchanged, starts at 80 ms, replaces lost frames by silence *of the same length*, and
  drops or repeats a single sample only when the fill has moved by a whole frame. At 50 ppm that is never within a two
  minute SSTV picture. Frames come whole, so the fill falls in steps of 160 samples: correct while one spare frame is
  left. Correcting later gave underruns at 200 ppm.
- Transmit: the radio corrects. **Measured**: a 60 s tone stayed within 0.004 ms of a straight line.

## Traps

| Symptom | Cause | Now |
|---|---|---|
| First 2 s of received audio lost, PulseAudio only | its null sink first takes a block of up to 2 s, then nothing until that has played | `PulseCard._settle()`: ready only when silence flows |
| One 20 ms block dropped now and then | `F_SETPIPE_SZ` 4096 gives a pipe of **one page**; a partly read page can't be refilled, so writes are cut short | normal pipe, fill limited with `FIONREAD` |
| Block dropped when another program opens the card | the pipe was still full from the start: 240 ms of delay and no room | drained before "ready"; while idle, silence is skipped if more than 3 frames wait |
| VOX transmission loses its end | VOX queues 300 ms before keying; the unkey didn't wait for the queue | `Bridge.drain`: what was captured before the release is sent first |
| QSSTV half as loud as other programs | it opens two channels and leaves the right one silent; the mix to mono takes the mean | `rfsound_tx` is stereo and `parec --channel-map=front-left` takes the left channel |
| Direwolf stays keyed 10 s and more | tried first for the line above: `route` inside `plug` in the ALSA device. Waiting for the end of playback (drain) then hangs | keep `60-rfsound.conf` as simple as it is |
| "already runs" for 10 s after a crash | the state file was believed by its age alone | the process is checked too |

## PTT

- Several clients can hold PTT; the last release counts. A closed connection releases. A time-out locks until release.
- After release: the queue, then `tail_ms` (200) of capture, which covers the sound server's delay and the radio's 60 ms.
  **Measured** in the end-to-end test: 135 to 175 ms of silence are left after the last sound.
- VOX is off by default: every desktop sound played to the card would go on the air.
- `rfsound_tx` must never be the default output.
