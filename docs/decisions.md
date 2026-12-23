# Decisions, prior art, open work

## Does it exist already? (searched 2026-12-23)

No finished program connected USRP audio to a virtual sound card with PTT for other programs.

| Project | What it is | Why not |
|---|---|---|
| [k-link](https://github.com/pyopower/k-link) (Apache-2.0) | virtual sound card, VOX and serial PTT on PipeWire | its radio side is a Bluetooth adapter; Linux only. The closest one, worth reading |
| [rusrp](https://github.com/n0mjs710/rusrp) (GPL-3.0) | USRP to a CM108 / CM119 sound chip | needs that hardware |
| [DVSwitch USRP_Client](https://github.com/DVSwitch/USRP_Client) | voice client with microphone and speaker | no virtual card, no PTT for others; last change 2021 |
| [radio-gateway](https://github.com/ukbodypilot/radio-gateway) | large gateway, USRP to AllStarLink | another purpose |
| [RadioFoundry #1222](https://github.com/RadioFoundry/RadioFoundry/issues/1222) | the radio itself as a USB sound card | a proposal, MD-UV380 first. **Look again before large work**: it could replace rfsound on some radios |

Also [#1456](https://github.com/RadioFoundry/RadioFoundry/issues/1456): USRP over a plain serial cable. For APRS alone the
radio's KISS over TCP (port 8001) needs no sound card.

## Decisions

| Decision | Why |
|---|---|
| Hamlib server for PTT, not a virtual serial port | the same on Windows, no driver; Direwolf, QSSTV, fldigi and WSJT-X speak it |
| `pactl` / `parec` / `pacat`, not PipeWire's own tools | one code for PulseAudio and PipeWire, Debian 12 to Ubuntu 24.04 |
| No own audio driver on Windows: VB-CABLE | a driver would have to be signed |
| Python, standard library only | nothing to install beside the package; one block every 20 ms is little work |
| User service, not a system service | the sound server belongs to the user's session |
| MIT | the owner's choice, as RadioFoundry |

## Open work, in the order the owner wants

1. QSSTV with a real picture
2. Windows with VB-CABLE. Linux only today: finding the USB adapter (`radio.find_usb`), `fcntl` and `termios` in
   `audio_pulse.py`, the choice in `default_card()`
3. Radios on a serial cable: ADPCM, PPP, no requests while transmitting

Not checked: the user service after installing the package; the transmit level of other radios and boards.
Could be reported to RadioFoundry (nobody has yet): `/status` and rigctld on P25 channels, the MD-9600 V4A/V5
level, *Mute APRS audio* silencing USRP.
