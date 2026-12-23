# Windows

`audio_winmm.py` (sound), `windows.py` (network adapter, processes, timer), `packaging/rfsound.iss` and
`build-windows.ps1` (installer). CI tests all of it on a Windows runner with the real VB-CABLE and the official
Direwolf. **Not tested: a real radio on Windows, and two cables.**

## Cables

- VB-CABLE is **one** cable. Its driver can't be installed twice (second device: status Error). HiFi-CABLE is a second,
  also donationware; CABLE-A to D come with a donation. HiFi-CABLE's driver installs, but no sound device had appeared
  on the CI runner without a restart.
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
| Time in steps of 16 ms | `time.monotonic()` before Python 3.13. Use `time.perf_counter()` everywhere |
| Two programs on one TCP port | `SO_REUSEADDR` allows that on Windows: off there |
| `os.kill(pid, 0)` ends the process | on Windows it isn't a question: `windows.running()` |
| Ctrl-C ignored | `Event.wait()` without a time can't be interrupted |
| A program without a window dies when it prints | `sys.stderr` is None: `redirect_output()` writes `%LOCALAPPDATA%\rfsound\rfsound.log` |

## Finding the radio

`GetAdaptersAddresses` gives each adapter's GUID and address; the registry (`Control\Network\{class}\{GUID}\Connection`,
`PnPInstanceId`) tells whether it is USB 1FC9:0096. As on Linux, only that adapter's address is used. RadioFoundry
binds Windows' own NCM driver on Windows 10 and 11. Written from the documentation, not yet seen with a radio.

## Measured in CI

8 s of 1900 Hz each way: no break, phase steps 0.0 degrees between 20 ms blocks. Full level both
ways: a peak of 12000 arrived as 12016, and at the radio as 9526 with the simulated radio's transmit level of 0.79.
