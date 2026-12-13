# micro:bit robot controller for Android

Use this guide for both controllers on the Xiaomi Pad 5 running HyperOS 1.0.6 / Android 13. **`/CREEPER` is the repository folder in the tablet's internal storage.** Both scripts are named `controller.py`, so check the parent folder when opening one in Pydroid 3.

| Choose a version | Open in Pydroid 3 | Bluetooth connection |
| --- | --- | --- |
| [Chrome instructions](chrome/README.md) | `/CREEPER/android/chrome/controller.py` | Google Chrome |
| [Pygame instructions](pygame/README.md) | `/CREEPER/android/pygame/controller.py` | Dillis BLE companion |

Both versions work offline once installed. Pygame also has a **Demo** mode for trying the controls without a robot.

## Get the project onto the tablet

Install [Pydroid 3](https://play.google.com/store/apps/details?id=ru.iiec.pydroid3) and [GitSync](https://play.google.com/store/apps/details?id=com.viscouspot.gitsync) from Google Play. If GitSync already manages `/CREEPER`, [pull the latest files](#get-updates) and skip the clone.

1. In File Manager, create an empty folder named `CREEPER` at the top of internal storage.
2. Open GitSync, choose **Client Mode** and review the [Android storage permission](https://gitsync.viscouspotenti.al/wiki/all-files-access) so GitSync can write the project files.
3. Select **GitHub → OAuth** and sign in. Choose **Clone remote repository** and select `dillidelllfin/dillis-creeper-map`. If GitSync asks for the URL, paste the following address.

   ```text
   https://github.com/dillidelllfin/dillis-creeper-map.git
   ```

4. Choose **Direct clone** and select the empty `/CREEPER` folder. Choose `main` if prompted. This puts `android` directly inside `/CREEPER`. If GitSync asks to overwrite existing files, cancel and check the destination.
5. Once the clone finishes, check that `/CREEPER/android/` contains `chrome`, `pygame` and this README.

For a USB transfer, copy the **contents** of the repository into `/CREEPER`. Keep the [Pygame background](pygame/background.gif) at `/CREEPER/android/pygame/background.gif`.

## Before driving

1. Turn on Bluetooth on the tablet. For an optional Xbox controller, pair it in Android Bluetooth settings and center the left stick.
2. Power on the micro:bit with the robot program running. It must provide the [Bluetooth UART service](https://makecode.microbit.org/reference/bluetooth/start-uart-service). Disconnect any other controller, PC or Raspberry Pi using the board.
3. **Lift the wheels off the ground for the first test.** Follow the [Chrome guide](chrome/README.md) or the [Pygame guide](pygame/README.md) to connect. In Pydroid 3, use the folder icon → **Open** to select the script, allow folder access if prompted, then tap **▶ Run**.
4. Briefly hold **Forward** and release it. Check that the wheels stop before putting the robot down. The robot firmware should also [stop the motors when Bluetooth disconnects](https://makecode.microbit.org/reference/bluetooth/on-bluetooth-disconnected) because a lost link can prevent the stop command from arriving.

## Controls

| Input | Move | Stop |
| --- | --- | --- |
| Touchscreen | Hold a direction | Release, slide off the button or tap **Stop** |
| Keyboard | Hold **W**, **A**, **S** or **D** | Release the key or press **Space** |
| Xbox controller | Move the left stick | Center the stick |

## Get updates

1. On the PC, commit the changes and push them to GitHub's `main` branch.
2. On the tablet, stop the robot, disconnect and close the script in Pydroid 3.
3. In GitSync, select the repository at `/CREEPER` on `main`. Tap **Pull Changes** in [Client Mode](https://gitsync.viscouspotenti.al/wiki/sync-options/in-app/client-mode) or **Download Changes** in [Sync Mode](https://gitsync.viscouspotenti.al/wiki/sync-options/in-app/sync-mode). Both download updates without uploading tablet edits.
4. Reopen the script from the correct folder using the table above. Follow the version guide to reconnect. If the Pygame APK changed, [install the updated companion](pygame/README.md#update-the-companion) first.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| A file is missing | Compare `/CREEPER/android/` with the [Android folder on GitHub](https://github.com/dillidelllfin/dillis-creeper-map/tree/main/android). GitSync only receives files pushed to GitHub. Check whether the clone created an extra folder inside `/CREEPER`. |
| GitSync blocks the update | Back up local edits and resolve any conflicts. **Force Pull** and **Download + Overwrite** can erase tablet changes. |
| The board is missing | Check Bluetooth, the active app's **Nearby devices** permission and whether another controller is connected. |
| The board connects but the robot does not move | Check that the firmware reads `w#`, `a#`, `s#`, `d#` and `stop#` from Bluetooth UART. Both versions send a direction when it changes and `stop#` on connection and release. |
