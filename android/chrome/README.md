# Chrome controller

Start with the [shared Android setup](../README.md). Install or update [Google Chrome](https://play.google.com/store/apps/details?id=com.android.chrome) on the tablet. The [Python script](controller.py) serves the controls locally using the standard library. Chrome handles Bluetooth. No extra Python packages are needed.

## Connect and drive

1. Run `/CREEPER/android/chrome/controller.py` in Pydroid 3. When the address appears, leave the script running and switch to Chrome on the same tablet.
2. Open [http://127.0.0.1:8765/](http://127.0.0.1:8765/). Bookmark the page for next time. Reload it if you just updated the script.
3. Tap **Connect**, allow Chrome to access **Nearby devices** if asked, and select your **BBC micro:bit**. Follow any pairing prompts. Wait for **Connected to** and the board's name.
4. Use the [shared controls](../README.md#controls). For an Xbox controller, press a gamepad button while Chrome is open. Chrome must recognize it as a standard gamepad.
5. To finish, tap **STOP**, then **Disconnect**. Stop the script in Pydroid 3. Run it again before opening the bookmark next time.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| The page does not load | Check that one copy of the Chrome script is running and that the address starts with `http://` and ends in `:8765/`. |
| **Connect** is unavailable | Open the local address in the full Chrome app on the tablet. See [Bluetooth troubleshooting](../README.md#troubleshooting). |
| The background is missing | Check that [your_image.gif](your_image.gif) is at `/CREEPER/android/chrome/your_image.gif`, beside the script. |

Desktop tests used Chrome with simulated Bluetooth. Testing on the physical tablet and robot is still pending.
