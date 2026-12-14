# Pygame controller

Start with the [shared Android setup](../README.md). The [Pygame script](controller.py) draws the controls directly on the tablet. You can try **Demo** with just Pydroid 3 and Pygame. To drive the robot, install the [Dillis BLE companion](DillisBLE.apk) once.

## Try Demo

1. In Pydroid 3, open **Pip**, search for `pygame` and install Pygame 2 if missing. If Pydroid prompts you for its repository plugin, follow the prompt.
2. Rotate the tablet to landscape and run `/CREEPER/android/pygame/controller.py`. Tap **Demo** at the bottom right of the number pad.
3. Hold a direction and look for its yellow border. Release it and check that **stop** lights up. Demo sends no Bluetooth commands.
4. Use Android **Back** or **Esc** to exit.

## Install Dillis BLE

1. In File Manager, open `/CREEPER/android/pygame/DillisBLE.apk`. This is a locally signed development build for Android 13 with [source code](ble/Main.java). Only install it from a copy of the project you trust.
2. If Android asks for permission to install apps from File Manager, use its **Settings** prompt, enable **Allow from this source** for File Manager, return and tap **Install**. Turn that permission off again after installation. Leave Play Protect enabled.
3. Open **Dillis BLE** and tap **Scan for micro:bits**. Allow [Nearby devices](https://developer.android.com/develop/connectivity/bluetooth/bt-permissions) when prompted. Tap **Scan** again after granting permission.

Dillis BLE keeps the Bluetooth connection open while Pygame is on screen. It uses Android's network permission for a socket that listens only on the tablet at `127.0.0.1:18765`. You do not need to enter this address.

## Connect and drive

1. In **Dillis BLE**, scan and select your board. Follow any Android pairing prompt. Wait for **Ready** and a four-digit code.
2. Leave Dillis BLE running. Switch to Pydroid 3, run `/CREEPER/android/pygame/controller.py` and tap the four digits within three minutes. The keypad submits the code automatically. This code links the two apps for one session and is separate from Bluetooth pairing.
3. Wait for **Connected - hold to move**. Use the [shared controls](../README.md#controls). Pygame reads the first two joystick axes with a 20% dead zone.
4. To finish, press **stop** and exit with **Back** or **Esc**. Leaving the control screen ends the session. Scan again in Dillis BLE for a new code next time.

## Troubleshooting

| Symptom | What to do |
| --- | --- |
| Pydroid reports `No module named pygame` | Install `pygame` through Pydroid's Pip menu on the tablet. |
| The background is solid blue | Check that [background.gif](background.gif) is at `/CREEPER/android/pygame/background.gif`, beside `controller.py` and `newmap.py`. The controller and map keypad display the [first frame](https://www.pygame.org/docs/ref/image.html) only. |
| The scan is empty | The scan looks for a name containing `micro` for 20 seconds. See [Bluetooth troubleshooting](../README.md#troubleshooting). |
| The board appears but no code arrives | Check pairing and the UART service. The board must accept writes to `6e400003-b5a3-f393-e0a9-e50e24dcca9e`. |
| The code is rejected or the link closes | Tap **Disconnect** in Dillis BLE and scan again. Five incorrect attempts end the session. If HyperOS stops Dillis BLE when switching apps, check its background battery settings. |

## Update the companion

If the APK changed after a [GitSync update](../README.md#get-updates), open `/CREEPER/android/pygame/DillisBLE.apk` in File Manager to install it. GitSync only updates the file on disk. Android requires the same signing key for an in-place update.

## Optional Windows build

The companion's [manifest](ble/AndroidManifest.xml) and [build script](ble/build.ps1) are included. Set `JAVA_HOME` to JDK 17 and `ANDROID_HOME` to an Android SDK with Platform 33 and Build Tools 33.0.2. From the repository root, run the following in PowerShell.

```powershell
.\android\pygame\ble\build.ps1
```

The script creates a local development key outside the project and replaces `android/pygame/DillisBLE.apk`. A build signed with your own key requires uninstalling the previous build before installing yours.

Desktop tests covered Pygame input and the local connection with simulated Bluetooth. The APK was compiled and its signature verified. Physical testing on a Xiaomi Pad 5 and micro:bit is still pending.
