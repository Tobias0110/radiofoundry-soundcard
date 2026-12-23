# For agents and developers

`rfsound` connects a RadioFoundry radio's USRP audio (UDP over USB) to a virtual sound card, with PTT over Hamlib.
What it does and how to use it: [README.md](README.md). **Read the knowledge base before changing code or measuring:**

| Page | Read it when you |
|---|---|
| [docs/radio.md](docs/radio.md) | talk to the radio: addresses, USRP, status, rig control, levels, limits |
| [docs/audio.md](docs/audio.md) | touch the sound card, timing, buffers or PTT |
| [docs/windows.md](docs/windows.md) | work on anything for Windows: cables, installer, its traps |
| [docs/windows-test.md](docs/windows-test.md) | want the steps for a person with a Windows PC and a radio |
| [docs/testing.md](docs/testing.md) | run tests, use the radio or an SDR, or judge a measurement |
| [docs/decisions.md](docs/decisions.md) | wonder why it is built this way, or whether something exists already; open work |

## Rules

1. **Never transmit without the owner's word for this session.** Ask whether a dummy load or an antenna is connected; a
   permission given for a dummy load ends when an antenna is connected. `tests/onair_sdr.py`, `rfsound tone` and any
   program with PTT transmit.
2. **Send network packets only to the radio's own address.** Others in 12.x, 13.x and 225.x go out on the air.
3. **Leave the radio as you found it**: zone, position, VFO frequency, mode, bandwidth. Note them before you change them.
4. **No private data in the repository**: no names, callsigns, DMR IDs, serial numbers, channel or zone names, home
   paths, received messages. A radio's 12.x.y.z address *is* its owner's DMR ID: write 12.x.y.z, or the manual's
   example 12.152.116.66. Test packets use N0CALL. `tests/test_privacy.py` catches some of this, not all.
5. **Add what you learn** to the page it belongs to, in the same commit: what happened, the cause, how it was found out.
   Say whether it was measured, read in the source, or is a guess. Correct a page that turns out wrong.
6. Standard library only in `rfsound/`; Python 3.9.
