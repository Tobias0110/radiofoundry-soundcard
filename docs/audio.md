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
- Transmit: the radio corrects. **Measured**: a 60 s tone stayed within 0.004 ms of a straight line. Its buffer needs one
  frame more than an even clock gives it: [radio.md](radio.md#usrp-audio). `CUSHION` (4 frames, 7 on Windows) has the frame
  that goes out early to spare.

## Traps

| Symptom | Cause | Now |
|---|---|---|
| First 2 s of received audio lost, PulseAudio only | its null sink first takes a block of up to 2 s, then nothing until that has played | `PulseCard._settle()`: ready only when silence flows |
| One 20 ms block dropped now and then | `F_SETPIPE_SZ` 4096 gives a pipe of **one page**; a partly read page can't be refilled, so writes are cut short | normal pipe, fill limited with `FIONREAD` |
| Block dropped when another program opens the card | the pipe was still full from the start: 240 ms of delay and no room | drained before "ready"; while idle, silence is skipped if more than 3 frames wait |
| The tone jumps by 0.8 ms early in 1 of 10 transmissions | the radio's buffer was nearly too empty and repeated samples | `EARLY_TICK`: one captured frame is sent early |
| VOX transmission loses its end | VOX queues 300 ms before keying; the unkey didn't wait for the queue | `Bridge.drain`: what was captured before the release is sent first |
| QSSTV half as loud as other programs | it opens two channels and leaves the right one silent; the mix to mono takes the mean | `rfsound_tx` is stereo and `parec --channel-map=front-left` takes the left channel |
| Direwolf stays keyed 10 s and more | tried first for the line above: `route` inside `plug` in the ALSA device. Waiting for the end of playback (drain) then hangs | keep `60-rfsound.conf` as simple as it is |
| "already runs" for 10 s after a crash | the state file was believed by its age alone | the process is checked too |

## A busy computer

**Measured** on 4 cores, PipeWire, 20 s of tone for each run, every sent frame recorded:

| Load | Longest time between two frames | Breaks in the sent audio | Silent frames put in by rfsound (`tx_empty`) |
|---|---|---|---|
| idle | 21.8 ms | 0 | 0 |
| 4 busy processes | 28 ms | 2 | 0 |
| 16 busy processes | 46 to 84 ms | 2 to 6 | 1 to 3 |
| 16, rfsound and its helpers at nice -11 | 31 to 36 ms | 2 to 4 | 0 to 1 |

- Most breaks are in the sound before we get it: eight recorders with buffers of 20 to 100 ms, at normal and at higher priority,
  all had the same 8 breaks in 60 s. They come from the playing program or the sound server.
- The rest is ours, `tx_empty`. A higher priority helps: RealtimeKit gives it without root (`busctl call
  org.freedesktop.RealtimeKit1 ... MakeThreadHighPriorityWithPID tti PID TID -- -11`). Not built in: two short runs
  are too little to say how much it helps.
- The radio's own buffer never ran dry in these runs. These breaks are not the
  [clicks at the start](radio.md#clicks-at-the-start-of-a-transmission), which come on an idle computer too.

## PTT

- Several clients can hold PTT; the last release counts. A closed connection releases. A time-out locks until release.
- After release: the queue, then `tail_ms` (200) of capture, which covers the sound server's delay and the radio's 60 ms.
  **Measured** in the end-to-end test: 135 to 175 ms of silence are left after the last sound.
- VOX is off by default: every desktop sound played to the card would go on the air.
- `rfsound_tx` must never be the default output.

## The login screen

GDM's login screen has a session of its own, for a system user (`gdm`), and services enabled for all users start there too.
With 0.1.1 that rfsound took port 4532, so the user's own failed with "Address already in use" and was started again
every 5 s, until GDM ended its session about 10 s after the login: **seen in the journal** on Ubuntu 24.04, ready after
16 s. It would also have connected to the radio. `ConditionUser=!@system` in the service keeps it away from all system
users, root too. Confirmed by a restart: the service is skipped there and the
user's own starts at once. The same can still happen when two
people are logged in at once: the first one has the radio.

## Connected to the wrong device

**Seen on 2026-12-24** on Ubuntu 24.04 (WirePlumber 0.4.17) after a login: PTT worked, but nothing of QSSTV's sound was sent.
`pw-link -l` showed our recorder on the monitor of the PC's *speakers*: the radio would have transmitted the desktop's
sound. Cause, reproduced in `tests/pipewire.sh`: when a stream appears before the device it asks for is known, the
session manager connects it to the default device, and WirePlumber 0.4 leaves it there (0.5 corrects it). At login all of
them start within the same second. Before the change above, the login screen's rfsound had delayed ours by 15 s and hidden this.

- So `open()` reads from `pactl` where our three streams are connected, and fails if one is wrong: the bridge tries again
  after 3 s. `_watch` looks again every 5 s (55 ms of `pactl`) and ends the card if a stream was moved.
- **Seen working** at the next login on the same PC: the card was right when it opened, the session manager moved the
  recorder to the speakers afterwards, `_watch` found it 5.5 s after "ready", and 1.6 s later the card was right again. So
  the check in `open()` alone isn't enough.
- `node.dont-reconnect` isn't the answer: it helps with 0.4, but with 0.5.8 the stream was connected to *both* devices.
- **When rfsound restarts, open programs lose the card**: the session manager gives them the PC's speakers and microphone,
  and 0.4 doesn't bring them back. They must be restarted.
