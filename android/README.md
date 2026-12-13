# micro:bit robot controller for Android

On a Xiaomi Pad 5 running HyperOS 1.0.6 / Android 13, use GitSync to get the project, Pydroid 3 to run [chrome_controller.py](chrome_controller.py), and Chrome to control the robot over Bluetooth. You need internet access to download or update the project. The controller runs locally on the tablet.

## Install the apps

Install or update these apps from Google Play.

- [GitSync](https://play.google.com/store/apps/details?id=com.viscouspot.gitsync) by ViscousPotential
- [Pydroid 3](https://play.google.com/store/apps/details?id=ru.iiec.pydroid3)
- [Google Chrome](https://play.google.com/store/apps/details?id=com.android.chrome)

The script uses Python's standard library. You can skip installing extra Python packages.

## Get the project with GitSync

Clone the repository once. If you already have a GitSync copy, skip to [Get updates](#get-updates).

1. Open **GitSync** and choose **Client Mode** during setup. When Android asks for [All files access](https://gitsync.viscouspotenti.al/wiki/all-files-access), review the permission and enable it so GitSync can write the project files.
2. Choose **GitHub** and tap **OAuth**. Sign in through the browser with an account that can access the repository. Return to GitSync and fill in the author details if prompted.
3. Choose **Clone remote repository** and select **dillidelllfin/dillis-creeper-map**. If GitSync asks for the repository URL, paste this address.

   ```text
   https://github.com/dillidelllfin/dillis-creeper-map.git
   ```

4. Choose **Nested clone** and select **Documents** in the tablet's internal storage. GitSync creates a folder named `dillis-creeper-map` inside it. If prompted to choose a branch, select `main`.
5. Wait for the clone to finish. In the tablet's file manager, open `Documents/dillis-creeper-map/android/`. Look for `chrome_controller.py` and `your_image.gif`. Keep the image beside the script to display the original background.

## Run the controller

1. Turn on Bluetooth on the tablet. Power on the micro:bit with the robot program running. Disconnect any PC or Raspberry Pi already connected to the board. The robot program must have the [Bluetooth UART service](https://makecode.microbit.org/reference/bluetooth/start-uart-service) enabled.
2. In **Pydroid 3**, tap the folder icon, choose **Open**, and select `Documents/dillis-creeper-map/android/chrome_controller.py`. Allow access to the folder if prompted.
3. Tap **▶ Run**. When the address appears, leave the script running and switch to **Chrome** on the same tablet.
4. Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Bookmark this page for next time.
5. Tap **Connect**, allow Chrome to access **Nearby devices** if asked, and select your **BBC micro:bit**. Follow any pairing prompts. Wait for the page to show **Connected to** and the board's name.

**For the first test, lift the wheels off the ground.** Hold **Forward** briefly and release it. Check that the wheels stop. A Bluetooth failure can prevent the stop command from arriving, so the robot program should also [stop the motors when Bluetooth disconnects](https://makecode.microbit.org/reference/bluetooth/on-bluetooth-disconnected).

| Input | Move | Stop |
| --- | --- | --- |
| Touchscreen | Hold a direction button | Release it or tap **STOP** |
| Keyboard | Hold **W**, **A**, **S** or **D** | Release the key or press **Space** |
| Xbox controller | Move the left stick | Center the stick |

For an Xbox controller, pair it in Android Bluetooth settings, open the controller page in Chrome, press a gamepad button and center the stick. Chrome must recognize the gamepad as a standard controller.

When finished, tap **STOP**, then **Disconnect**. Stop the script in Pydroid 3. The next time you want to drive, run the script again before opening the bookmark.

## Get updates

1. On the PC, commit the changes and push them to the repository's `main` branch. GitSync can only download files that have reached GitHub.
2. On the tablet, disconnect the robot, stop the script and close the file in Pydroid 3.
3. In GitSync, open **dillis-creeper-map** on `main`. Select **Pull Changes** in [Client Mode](https://gitsync.viscouspotenti.al/wiki/sync-options/in-app/client-mode) or **Download Changes** in [Sync Mode](https://gitsync.viscouspotenti.al/wiki/sync-options/in-app/sync-mode). Both download updates without uploading tablet edits.
4. After the update finishes, reopen `android/chrome_controller.py` from the same folder in Pydroid 3. Tap **▶ Run**, reload the page in Chrome and tap **Connect**.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| The script is missing | Check that `android/chrome_controller.py` appears on the [GitHub main branch](https://github.com/dillidelllfin/dillis-creeper-map/tree/main/android). If it only exists on the PC, commit and push it, then pull again. |
| GitSync blocks the update | Check for uncommitted tablet edits or a merge conflict. Back up edits you want to keep before resolving them. **Force Pull** and **Download + Overwrite** can erase local changes. |
| Chrome cannot load the page | Check that one copy of the script is running in Pydroid 3 and that the address starts with `http://` and ends in `:8765/`. |
| **Connect** is unavailable or the board is missing | Open the page in Chrome. Check Bluetooth, Chrome's **Nearby devices** permission and whether another device is connected to the board. |
| The board connects but the wheels do not move | Check that the robot reads `w#`, `a#`, `s#`, `d#` and `stop#` over Bluetooth UART. The controller sends a direction once per change and sends `stop#` on connection and release. |

The controller has been tested in desktop Chrome with simulated Bluetooth. Testing on the physical tablet and robot is still pending.
