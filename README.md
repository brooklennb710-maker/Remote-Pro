# Remote Pro for Windows

Open **Remote Pro** on the desktop or double-click **Start Remote Pro.cmd**.
The first launch on a new PC requires Python 3.14 x64 and internet access to install the libraries. The remote runs locally. The desktop app uses Edge or Chrome.

On first launch, Remote Pro reads the Roku configuration under Documents\Strata\Workspace\roku-remote if present. It copies the address, wake MAC, name and favorites into its own settings. It never writes to the original project.

## Connect a TV

Open the TV selector at the top. Choose **Add Wi-Fi TV**, then **Find TVs nearby**. Select a result and press **Connect**. For a missing TV, choose its operating system and enter the address from its network settings. The PC can be on Ethernet if it reaches the same network.

| System | Setup and limits |
| --- | --- |
| Roku TV or player | Enable Control by mobile apps in the Roku system settings. Fast TV start can help wake a sleeping TV. A player may lack TV power, volume and input control. |
| LG webOS | Enable LG Connect Apps or mobile control if needed and accept the TV prompt. Add the MAC under Manage TV for Wake-on-LAN. |
| Samsung Tizen | Allow Remote Pro on the TV. Uses the modern WebSocket remote on port 8002, with 8001 fallback on connection refusal. Installed app lists vary. |
| Android TV or Google TV | Needs Android TV Remote Service. Enter the six-character on-screen code. The Apps list contains suggestions. Only installed packages can launch. An Android-based television may use this profile regardless of its brand. |
| Bluetooth LE keyboard | Experimental. Start from Settings → Bluetooth keyboard on the PC. Choose the PC from the TV's keyboard or accessories menu and accept the intended pairing. Stop the keyboard in the same menu. The PC must support LE peripheral mode. Some TVs filter out PCs or support only classic Bluetooth, audio, or a specific remote. Navigation uses keyboard keys. Media buttons depend on the receiver. Text uses a US keyboard layout. |

The remote cannot send infrared or control every smart TV. For a TV that only takes infrared commands, use a compatible network IR bridge with its own software, or connect a supported streaming device for content navigation.

If a TV moves to a new address, use the three dots beside the saved TV to edit its address and keep favorites. This menu also allows renaming, pairing again, entering a wake MAC, or removing the TV. If you need to revoke a TV pairing completely, remove the PC in the TV settings too.

## Controls

- Hold the arrows, volume or channel buttons to repeat. Choose the hand icon to swipe and tap.
- Choose All apps and use the stars to pin or unpin up to twelve favorites per TV.
- Open the TV's text field before sending text. Some apps block remote typing.
- Arrow keys move. Enter selects. Esc or Backspace goes back. H goes home. Space controls playback. M mutes. + and - change volume. K opens the keyboard. 1 through 9 open favorites. Comma and period rewind and fast-forward.
- Sleep sends an explicit off or sleep command to the selected Roku, Android or LG TV. The PC must stay awake. Samsung and Bluetooth have no sleep timer here because power toggle could wake a sleeping TV.
- Network wake depends on the TV staying reachable or supporting Wake-on-LAN. In More, use Wake TV when the address is saved.

## Phone and privacy

In Settings → Phone remote, enable access and scan the QR code on the same trusted Wi-Fi. Keep the PC awake. If prompted, allow private-network access for this app only on your home network. A guest network, VPN or firewall may block access.

The PC window uses loopback by default. Sharing opens TCP 8773 on the selected local interface and gives anyone with the link control of saved TVs, favorites and timers. It uses local HTTP. Keep the link private and avoid sending passwords. Stop phone access to invalidate the link. Settings → Quit ends all sessions and timers immediately. Otherwise the server normally exits after about 95 seconds without a remote page checking in and with no pending timer.

Settings, TV pairing tokens, Android certificates and the dedicated browser profile are stored under %LOCALAPPDATA%\RemotePro. Treat that directory as private. The desktop shortcut uses the installed copy under that directory. The supplied folder also includes a standalone launcher for running the source copy.

## Offline checks

From this folder run the following in PowerShell.

    & "$env:LOCALAPPDATA\RemotePro\env\Scripts\python.exe" selftest.py -v

The tests use the included fake Roku server on loopback and simulated adapters. They do not control a physical TV.

