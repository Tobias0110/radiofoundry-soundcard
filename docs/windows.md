# Windows

`audio_winmm.py` (sound), `windows.py` (network adapter, processes, timer), `packaging/rfsound.iss` and
`build-windows.ps1` (installer). CI tests all of it on a Windows runner with the real VB-CABLE and the official
Direwolf. The owner tried it by hand on 2026-12-23 with Windows 10 (22H2, build 19045), an MD-9600 and two cables:
everything in [windows-test.md](windows-test.md) works. **Not tested: Windows 11 and other radios.**

## Cables

- VB-CABLE is **one** cable. Its driver can't be installed twice (second device: status Error). HiFi-CABLE is a second,
  also donationware; CABLE-A to D come with a donation. HiFi-CABLE's driver installs, but no sound device had appeared
  on the CI runner without a restart.
- **HiFi-CABLE needs the same sample rate on its input and its output**, [says VB-Audio](https://vb-audio.com/Cable/);
  VB-CABLE needs no configuration. After installing it on the owner's PC the input stood at 48000 Hz and the output at
  44100 Hz: lots of clicks, no APRS packet decoded. With the output at 48000 Hz too it was clean. **44100 Hz at both
  ends clicked a lot too**, so the same rate alone isn't enough; why is not known. rfsound opens the
  cable with 8000 Hz and Windows converts.
- So Status and the log warn when an end of HiFi-CABLE in use isn't at 48000 Hz (`CableCard.warning`). The rate is the
  device's Default Format, read each time from the registry (`MMDevices\Audio\...\Properties`, not documented by
  Microsoft); the way from a WinMM number to the device is `DRV_QUERYFUNCTIONINSTANCEID`. If it can't be read there is
  no warning. CI reads VB-CABLE's rates this way. With a real HiFi-CABLE on Windows 10 the warning came at
  44100 Hz and went at 48000 Hz without restarting rfsound.
- One cable for both directions (`CableCard.shared`) works because the radio is half duplex and PTT comes from Hamlib.
  What we capture while receiving is our own output: the queue is replaced by silence at the start of a transmission,
  and **VOX stays off**: it would transmit what we receive.
- The device is "CABLE Input (VB-Audio Virtual C" or "**Speakers** (VB-Audio Virtual Cabl", translated on other
  Windows languages. So `_match` also looks at the driver's name in brackets. WinMM cuts names to 31 characters.
  "CABLE In 16 Ch" is another entrance to the same cable: ignored.
- Installing VB-CABLE can make it Windows' default output: every system sound would go to the radio. We warn.

## Direwolf

**The official Windows build has no Hamlib** ("Windows version of direwolf does not support HAMLIB", 1.8.1). Its PTT is a
COM port, a CM108 or none. So on Windows Direwolf transmits by VOX, and that needs two cables. Receiving works with one.
It buffers its output when that goes to a file: a test must read the KISS port instead.

## Traps

| Symptom | Cause |
|---|---|
| `waveInOpen` fails with error 1 | the privacy setting *Let desktop apps access your microphone*; on a runner `ConsentStore\microphone\NonPackaged` = Allow |
| Gaps of audio | Windows is less punctual: blocks came 1 to 59 ms apart instead of 20. Now 6 captured frames of cushion, 5 of play queue at the start, high priority, `timeBeginPeriod(1)` |
| The end of a transmission cut | "played" is told long before the sound has passed the cable: `CableCard.delay` 0.15 s is added to `tail_ms` |
| Clicks in received audio, "lost" and "underruns" stay near 0 | HiFi-CABLE's sample rate, see [Cables](#cables) |
| Time in steps of 16 ms | `time.monotonic()` before Python 3.13. Use `time.perf_counter()` everywhere |
| Two programs on one TCP port | `SO_REUSEADDR` allows that on Windows: off there |
| `os.kill(pid, 0)` ends the process | on Windows it isn't a question: `windows.running()` |
| Ctrl-C ignored | `Event.wait()` without a time can't be interrupted |
| The log is empty while rfsound runs | `rfsoundw` with another command opened it anew. Only `run` writes it now |
| A program without a window dies when it prints | `sys.stderr` is None: `redirect_output()` writes `%LOCALAPPDATA%\rfsound\rfsound.log` |

## Finding the radio

`GetAdaptersAddresses` gives each adapter's GUID and address; the registry (`Control\Network\{class}\{GUID}\Connection`,
`PnPInstanceId`) tells whether it is USB 1FC9:0096. As on Linux, only that adapter's address is used. RadioFoundry
binds Windows' own NCM driver on Windows 10 and 11. Seen working with an MD-9600 on Windows 10, without installing a
driver.

## Measured in CI

8 s of 1900 Hz each way: no break, phase steps 0.0 degrees between 20 ms blocks. Full level both
ways: a peak of 12000 arrived as 12016, and at the radio as 9526 with the simulated radio's transmit level of 0.79.
