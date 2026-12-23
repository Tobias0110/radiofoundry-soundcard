# Testing on a Windows PC with a real radio

About 30 minutes. All steps worked with Windows 10 (22H2), an MD-9600 and Direwolf 1.8.1. **Reports about Windows 11 and
other radios are welcome.**

You need Windows 10 or 11 (64 bit), an MD-9600, MD-UV380, MD-UV390, RT3S or DM-1701 with RadioFoundry, its USB cable, and
a **dummy load**; for step 6 an antenna. Only steps 5 and 7 transmit.

## 1. Install the cable

1. Download VB-CABLE from <https://vb-audio.com/Cable/>, and unpack the ZIP file completely.
2. Right-click `VBCABLE_Setup_x64.exe`, **Run as administrator**, Install Driver.
3. Restart Windows.
4. Settings > System > Sound > Output: choose your **normal speakers**. VB-CABLE likes to become the default, and then
   every Windows sound would go to the radio.
5. Settings > Privacy & security > Microphone: turn on microphone access, and **Let desktop apps access your
   microphone**.

## 2. Install rfsound

1. Run `radiofoundry-soundcard_0.1.0_setup.exe`. It is in the project's `dist` folder, and on GitHub under Actions > the
   newest run on main > Artifacts > windows-setup.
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
Your program records from CABLE Output (VB-Audio Virtual
Radio       MD-9600 at 12.x.y.z
Channel     <name>, 144.6375 MHz, FM
State       idle
```

| Instead you see | Do this |
|---|---|
| Sound card not available | step 1, points 3 and 5. Then Stop and Start in the Start menu |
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

## 6. Direwolf with one cable: receive

1. Download `direwolf-1.8.1-..._x86_64.zip` from <https://github.com/wb2osz/direwolf/releases> and unpack it.
2. In its folder make a text file `rf.conf` (replace N0CALL by your callsign):

   ```
   ADEVICE "CABLE Output" "CABLE Input"
   ARATE 48000
   CHANNEL 0
   MYCALL N0CALL
   MODEM 1200
   ```

   If Status shows other names, use their beginning.
3. Set the radio to 144.800 MHz FM, squelch 0, and *APRS > Mute APRS audio* off. Connect an antenna for this step: with
   this file and VOX off, Direwolf can't key the radio.
4. In a command prompt in that folder: `direwolf -c rf.conf` (in PowerShell `.\direwolf -c rf.conf`). Stations should
   appear. "Audio input level is too high" is harmless; `rx_gain_db = -6` in the settings file makes it quieter.

## 7. Direwolf with two cables: transmit by VOX

Direwolf for Windows can't use Hamlib, so it needs VOX, and VOX needs a second cable.

1. Download and install **HiFi-CABLE & ASIO Bridge** from <https://vb-audio.com/Cable/>, restart, and check the default
   output again (step 1.4).
2. **Set HiFi-CABLE to 48000 Hz at both ends.** In our test the input was at 48000 Hz but the output at
   44100 Hz by default: the received sound was full of clicks and Direwolf decoded nothing. 44100 Hz at both ends was
   no better.
   1. Press Windows+R, type `mmsys.cpl`, Enter: the old Sound window opens.
   2. **Playback** tab: double-click **Hi-Fi Cable Input** > **Advanced** > Default Format: **2 channel, 24 bit, 48000 Hz**, OK.
   3. **Recording** tab: the same with **Hi-Fi Cable Output**.
   Versions after 0.1.0 show a warning in Status while one end has another rate.
3. Start menu > RadioFoundry sound card > **Settings** opens the settings file in Notepad. Remove the `#` before `vox` and
   write `vox = yes`. Save. (Version 0.1.0 has no such entry: `"%LOCALAPPDATA%\Programs\rfsound\rfsound.exe" config`
   names the file.)
4. Start menu: Stop, then Start. Status now shows **Hi-Fi Cable Output** as the device to record from, and "and VOX".
5. **Connect the dummy load again**, and go back to the channel of step 3. Change `rf.conf`:

   ```
   ADEVICE "Hi-Fi Cable Output" "CABLE Input"
   ```

   and add a beacon: `PBEACON delay=0:10 every=1 symbol="car" lat=48^00.00N long=16^00.00E comment="test"`
6. `direwolf -c rf.conf`. After 10 seconds the radio should transmit for about two seconds, and stop. Any other receiver with
   Direwolf should decode it.
7. Stop Direwolf with Ctrl-C.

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

1. With HiFi-CABLE: both ends must be at 48000 Hz, step 7.2. Then Stop and Start, and start Direwolf again.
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
