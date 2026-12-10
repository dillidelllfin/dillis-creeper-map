# Connecting an Xbox gamepad

This guide is for a Raspberry Pi running Raspberry Pi OS and a Bluetooth-capable Xbox controller, such as an Xbox Series controller or Xbox One controller model 1708. Older Xbox One and Xbox 360 wireless controllers do not support Bluetooth. The Pi also needs built-in Bluetooth or a compatible Bluetooth adapter.

## Pair the controller

1. Turn on the controller with the Xbox button.
2. Press and hold the pairing button until the Xbox button flashes rapidly.
3. Open a terminal on the Pi and start the Bluetooth tool:

   ```bash
   bluetoothctl
   ```

4. At the `bluetoothctl` prompt, enter:

   ```text
   power on
   agent on
   default-agent
   scan on
   ```

5. Find **Xbox Wireless Controller** in the scan output and note its address. Replace the example address below with your controller's address:

   ```text
   scan off
   pair AA:BB:CC:DD:EE:FF
   trust AA:BB:CC:DD:EE:FF
   connect AA:BB:CC:DD:EE:FF
   quit
   ```

   Approve any pairing prompt if one appears. To reconnect later, turn on the controller; if it does not reconnect automatically, use `bluetoothctl` and the `connect` command again.

## Configure the input device

Install the Python dependencies on the Pi:

```bash
sudo apt update
sudo apt install python3-evdev python3-pygame python3-bleak
```

If `python3-bleak` is unavailable in your Raspberry Pi OS release, install Bleak in a Python virtual environment and use that environment to run the program. Make sure Pygame and evdev are available there too.

List the input devices and find the event path for the controller:

```bash
python3 -m evdev.evtest
```

The program currently opens **`/dev/input/event5`**. If the controller has a different event path, update the path in `main with pygame.py` before starting the program. Event numbers can change after reconnecting or rebooting, so check the path again if the controller stops being detected.

If you get a permission error when opening the device, add your user to the `input` group, then log out and back in:

```bash
sudo usermod -aG input "$USER"
```

Members of the `input` group can read other input devices too, including keyboards.

## Run the program

From the project directory, run:

```bash
python3 'main with pygame.py'
```

The program first searches for a micro:bit and connects to it. A gamepad is optional: if it or the evdev library is unavailable, use the on-screen buttons with the mouse. If a gamepad is connected at startup, the program opens it and prints its name. Move the left stick to control movement: up sends `w`, down sends `s`, left sends `a`, and right sends `d`. Returning the stick to the center sends `stop`. The active on-screen button appears pressed, with a dark fill and yellow border. Diagonal movement uses the direction of the axis moved furthest. A small dead zone around the center prevents stick drift from triggering movement. Restart the program after connecting or reconnecting a gamepad.

If pairing fails, check that the controller is in pairing mode and is not connected to another device. If the gamepad cannot be opened, check its event path and your input-device permissions.

## Keyboard controls

With the program window focused, press **W**, **A**, **S**, or **D** for forward, left, backward, or right. Press **Space** to stop. The matching on-screen button appears pressed and the same command is sent as when clicking it. A keyboard movement command stays active after you release the key, until you choose another command or press Space.
