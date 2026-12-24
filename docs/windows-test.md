# Testing on a Windows PC with a real radio

About 30 minutes. It worked with Windows 10 (22H2), an MD-9600 and Direwolf 1.8.1; there the cables were installed one
after the other, and Direwolf sent with its default `TXDELAY`. **Reports about Windows 11 and
other radios are welcome.**

You need Windows 10 or 11 (64 bit), an MD-9600, MD-UV380, MD-UV390, RT3S or DM-1701 with RadioFoundry, its USB cable, and
a **dummy load**; for step 6 an antenna. Only steps 5 and 7 transmit.

This is the setup for receiving **and** transmitting, with two virtual audio cables: your program transmits through
VB-CABLE and receives through HiFi-CABLE.

## 1. Install the two cables

1. Download **VB-CABLE** and **HiFi-CABLE & ASIO Bridge** from <https://vb-audio.com/Cable/>, and unpack both ZIP files
   completely.
2. Right-click `VBCABLE_Setup_x64.exe`, **Run as administrator**, Install Driver. Then the same with HiFi-CABLE's setup.
3. Restart Windows.
4. Settings > System > Sound > Output: choose your **normal speakers**. A cable likes to become the default, and then
   every Windows sound would go to the radio.
5. Settings > Privacy & security > Microphone: turn on microphone access, and **Let desktop apps access your
   microphone**.
6. **Set HiFi-CABLE to 48000 Hz at both ends.** In our test the input was at 48000 Hz but the output at 44100 Hz by
   default: the received sound was full of clicks and Direwolf decoded nothing. 44100 Hz at both ends was no better.
   1. Press Windows+R, type `mmsys.cpl`, Enter: the old Sound window opens.
   2. **Playback** tab: double-click **Hi-Fi Cable Input** > **Advanced** > Default Format: **2 channel, 24 bit, 48000 Hz**,
      OK.
   3. **Recording** tab: the same with **Hi-Fi Cable Output**.

## 2. Install rfsound

1. Run `radiofoundry-soundcard_0.1.2_setup.exe` from the
   [latest release](https://github.com/Tobias0110/radiofoundry-soundcard/releases/latest).
2. Windows warns because the file isn't signed: **More info**, **Run anyway**.
3. Leave "Start now" on.

## 3. Connect the radio

1. Connect the dummy load. Choose an **FM channel** you may transmit on, with low power.
2. Connect the USB cable. On the radio: **Tools > USB network** ("Switch USB to network"). Wait 15 seconds.

## 4. Look at the status

Start menu > RadioFoundry sound card > **Status**. It should look like this:

```
Sound card  ready
Your program plays to     CABLE Input (VB-Audio Virtual C
Your program records from Hi-Fi Cable Output (VB-Audio Hi
Radio       MD-9600 at 12.x.y.z
Channel     <name>, 144.6375 MHz, FM
State       idle
```

| Instead you see | Do this |
|---|---|
| Sound card not available | step 1, points 3 and 5. Then Stop and Start in the Start menu |
| records from **CABLE** Output | HiFi-CABLE isn't there: step 1, points 2 and 3. Then Stop and Start |
| Warning: Hi-Fi Cable ... is at 44100 Hz | step 1, point 6 |
| Radio not found | look at *If the radio isn't found* below |
| rfsound isn't running | Start in the Start menu; if it ends again, keep the log file |

Then open the squelch on the radio (level 0), or let somebody transmit to it, and look at Status again: **State receiving**, and
"Received ... frames" grows. "lost" and "underruns" should stay near 0.

## 5. Transmit (dummy load!)

Open a command prompt and type:

```
"%LOCALAPPDATA%\Programs\rfsound\rfsound.exe" tone
```

The radio transmits a clean 1 kHz tone for 3 seconds: listen with a second receiver. It should have no gaps, and the radio
must stop by itself.

## 6. Direwolf: receive

1. Download `direwolf-1.8.1-..._x86_64.zip` from <https://github.com/wb2osz/direwolf/releases> and unpack it.
2. In its folder make a text file `rf.conf` (replace N0CALL by your callsign):

   ```
   ADEVICE "Hi-Fi Cable Output" "CABLE Input"
   ARATE 48000
   CHANNEL 0
   MYCALL N0CALL
   MODEM 1200
   TXDELAY 180
   ```

   The first device is for receiving, the second for transmitting. If Status shows other names, use their beginning.
   `TXDELAY 180` is explained in the [README](../README.md#direwolf-on-linux-packet-aprs).
3. Set the radio to 144.800 MHz FM, squelch 0, and *APRS > Mute APRS audio* off. Connect an antenna for this step: with
   this file and VOX still off, Direwolf can't key the radio.
4. In a command prompt in that folder: `direwolf -c rf.conf` (in PowerShell `.\direwolf -c rf.conf`). Stations should
   appear. "Audio input level is too high" is harmless; `rx_gain_db = -6` in the settings file makes it quieter.
5. Stop Direwolf with Ctrl-C.

## 7. Direwolf: transmit by VOX

Direwolf for Windows can't use Hamlib. So rfsound transmits whenever Direwolf plays sound.

1. **Connect the dummy load again**, and go back to the channel of step 3.
2. Start menu > RadioFoundry sound card > **Settings** opens the settings file in Notepad. Remove the `#` before `vox` and
   write `vox = yes`. Save.
3. Start menu: Stop, then Start. Status now shows "and VOX".
4. Add a beacon to `rf.conf`: `PBEACON delay=0:10 every=1 symbol="car" lat=48^00.00N long=16^00.00E comment="test"`
5. `direwolf -c rf.conf`. After 10 seconds the radio should transmit for about three seconds, and stop. Any other receiver
   with Direwolf should decode it.
6. Stop Direwolf with Ctrl-C, and remove the beacon's line.

## With VB-CABLE alone

One cable is enough for receiving, and for transmitting with programs that have Hamlib. The input is then "CABLE Output"
instead of "Hi-Fi Cable Output". VOX stays off, so Direwolf can't transmit.

## What to report

| | |
|---|---|
| Windows version | `winver` |
| Radio and firmware version | |
| Steps that worked, and the first that didn't | |
| The whole text of Status, in steps 4, 5 and 7 | |
| The log | `%LOCALAPPDATA%\rfsound\rfsound.log` |

Status and log contain your radio's address, which is your DMR ID.

### If you hear clicks, or Direwolf decodes nothing

1. With HiFi-CABLE: both ends must be at 48000 Hz, step 1.6. Then Stop and Start, and start Direwolf again.
2. Status: if "lost" or "underruns" keep growing, the trouble is between radio and PC, or the PC is busy. If they
   don't, it is behind rfsound: the cable or the program.

### If the radio isn't found

1. Device Manager > Network adapters: is there a new adapter when the radio is connected? A yellow sign?
2. Command prompt: `ipconfig` should show an address that begins with **13.**
3. This tells what rfsound looks for. In PowerShell; add its output to the report:

   ```powershell
   Get-NetAdapter | Format-List Name, InterfaceDescription, Status, PnPDeviceID
   ```

   The radio should be there with `USB\VID_1FC9&PID_0096`.

## Remove everything

Settings > Apps: RadioFoundry sound card. VB-CABLE and HiFi-CABLE: run their setup again as administrator, Remove Driver.
Settings and log stay in `%APPDATA%\rfsound` and `%LOCALAPPDATA%\rfsound`. On the radio: Tools > USB network off, or
switch it off and on.
