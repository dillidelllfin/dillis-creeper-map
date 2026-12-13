"""Run in Pydroid 3, then open http://127.0.0.1:8765 in Chrome on the same tablet.

Keep your_image.gif beside this script for the original background (optional).
Chrome handles Bluetooth directly. Python only serves the local control page.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


# The tablet runs two independent parts of the controller:
#   1. Pydroid serves the page and optional background over loopback.
#   2. Chrome draws the controls, reads input and writes directly to the micro:bit.
# No driving commands pass through Python. After editing this file, restart
# the script and reload Chrome so both parts use the new version.
#
# Keep the HTML, CSS and JavaScript together so the page can run offline.
# The raw string preserves JavaScript escapes. Encode once because the HTTP
# response body and its Content-Length are measured in bytes.
PAGE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>micro:bit remote</title>
<link rel="icon" href="data:,">
<style>
  * { box-sizing: border-box }
  /* The middle row takes the space left by the connection bar and hint.
     Dynamic viewport height follows Chrome's address bar as it expands.
     The gradient is visible when the optional GIF is missing. */
  body {
    margin: 0; height: 100dvh; min-height: 330px; display: grid;
    grid-template-rows: auto 1fr auto; color: white; font: 16px system-ui;
    background: url(/sky.gif) center / cover no-repeat, linear-gradient(#343763, #888dc8 60%, #473758);
    user-select: none; overscroll-behavior: none;
  }
  header, footer { display: flex; align-items: center; background: #191934eb; padding: 12px 4vw; gap: 14px }
  header strong { font-size: clamp(18px, 3vw, 26px) }
  #status { color: #d6d8fa; font-size: 15px; overflow-wrap: anywhere }
  .ready #status { color: #88f0cc }
  footer { justify-content: center; text-align: center; font-weight: 500 }
  /* Keep a held finger on the controls from initiating a browser pan or zoom. */
  button {
    color: inherit; background: #2a2d56; border: 2px solid #b8bef7; border-radius: 18px;
    font: bold clamp(13px, 2.5vmin, 21px) system-ui; cursor: pointer;
    touch-action: none; -webkit-tap-highlight-color: transparent;
  }
  #connect { margin-left: auto; padding: 12px 20px; background: #99f3d5; color: #162842; border: none; border-radius: 12px }
  .ready #connect { background: #e1e3ff }
  /* The grid names match the command IDs below. Cap the pad size in both
     orientations so the labels and the center STOP button stay together. */
  main {
    place-self: center; display: grid; gap: clamp(9px, 2vmin, 18px);
    grid-template: ". w ." 1fr "a stop d" 1fr ". s ." 1fr / 1fr 1fr 1fr;
    width: min(94vw, 92dvh, 620px); height: min(88vw, 100dvh - 164px, 540px);
  }
  main button {
    display: grid; justify-items: center; align-content: center; gap: 4px;
    box-shadow: 0 6px #191934, inset 0 4px #ffffff20; padding: 0;
  }
  /* Draw one upward arrow and rotate it using each button's --angle.
     STOP overrides the clipping shape to produce a square. */
  main button::before {
    content: ""; width: clamp(16px, 6vmin, 46px); aspect-ratio: 1;
    background: currentColor; transform: rotate(var(--angle, 0deg));
    clip-path: polygon(50% 0,100% 52%,65% 52%,65% 100%,35% 100%,35% 52%,0 52%);
  }
  #stop { background: #be354f; border-color: #ffe4e4 }
  #stop::before { clip-path: inset(8% round 12%) }
  main button.active, #stop:active { transform: translateY(5px); box-shadow: none; border-color: #ffe675; background: #185d59 }
  button:disabled { cursor: default; filter: saturate(.55); opacity: .85 }
  @media (max-height: 460px) {
    header, footer { padding-block: 5px; font-size: 13px }
    main { height: calc(100dvh - 106px) }
  }
</style>
<header>
  <div><strong>micro:bit remote</strong><div id="status" role="status">Disconnected</div></div>
  <button id="connect">Connect</button>
</header>
<!-- Each button ID is also its UART command, without the trailing #.
     The labels can change independently. Keep controls disabled until
     the initial stop write succeeds. -->
<main aria-label="Drive controls">
  <button id="w" style="grid-area:w" disabled>Forward</button>
  <button id="a" style="grid-area:a; --angle:-90deg" disabled>Left</button>
  <button id="stop" style="grid-area:stop" disabled>STOP</button>
  <button id="d" style="grid-area:d; --angle:90deg" disabled>Right</button>
  <button id="s" style="grid-area:s; --angle:180deg" disabled>Backward</button>
</main>
<footer>Hold a direction to move. Release to stop.</footer>
<script>
"use strict";
// UUIDs for this micro:bit's Bluetooth UART service and its receive endpoint.
// "Receive" is from the board's perspective: Chrome writes commands here.
const serviceId = "6e400001-b5a3-f393-e0a9-e50e24dcca9e";
const receiveId = "6e400003-b5a3-f393-e0a9-e50e24dcca9e";
const connect = document.querySelector("#connect");
const statusLine = document.querySelector("#status");
const buttons = document.querySelectorAll("main button");
const encoder = new TextEncoder();
// link belongs to one connection attempt, including its own write queue.
// owner identifies the input currently driving: a numeric pointer ID,
// a keyboard code, "stick", or null when no input has control.
let link = null, owner = null, stickReady = false;

// The Connect button has a separate disabled state while a Bluetooth
// operation is in progress, so a second tap cannot start another session.
function controls(enabled) {
  document.body.classList.toggle("ready", enabled);
  for (const button of buttons) button.disabled = !enabled;
  connect.textContent = enabled ? "Disconnect" : "Connect";
}

function closeLink(session, message) {
  // A delayed callback from a previous connection must not clear a new one.
  if (link !== session) return;
  link = null;
  owner = null;
  stickReady = false;
  controls(false);
  connect.disabled = false;
  statusLine.textContent = message;
  for (const button of buttons) button.classList.remove("active");
  // Remove the listener first so a deliberate disconnect keeps its own
  // status message instead of reporting an unexpected connection loss.
  session.device.removeEventListener("gattserverdisconnected", session.lost);
  if (session.device.gatt.connected) session.device.gatt.disconnect();
}

// Serialize GATT writes. A stop cancels any motion still waiting to be sent.
async function send(command) {
  const session = link;
  if (!session?.rx) return;
  // An in-flight write cannot be recalled. Clear only the waiting commands
  // so STOP is next, even if the stick changed direction several times.
  if (command === "stop") session.pending.length = 0;
  if (session.pending.at(-1) !== command) session.pending.push(command);
  for (const button of buttons)
    button.classList.toggle("active", button.id === command && command !== "stop");
  // While a write awaits Bluetooth, other input handlers can append work.
  // Only the original caller drains the queue, one GATT operation at a time.
  if (session.busy) return;
  session.busy = true;
  try {
    while (link === session && session.pending.length) {
      // The robot parses UTF-8 commands terminated by '#', such as 'w#'
      // and 'stop#'. Use the write mode advertised by the characteristic.
      // A completed write does not confirm that the motors have stopped.
      const data = encoder.encode(session.pending.shift() + "#");
      if (session.rx.properties.writeWithoutResponse)
        await session.rx.writeValueWithoutResponse(data);
      else
        await session.rx.writeValueWithResponse(data);
    }
    // For a user-requested disconnect, finish the stop write before
    // closing the link. On radio loss the board must stop its own motors.
    if (session.closing) closeLink(session, "Disconnected");
  } catch (error) {
    closeLink(session, "Write failed. Check the robot and reconnect. " + error.message);
  } finally {
    session.busy = false;
  }
}

function stop() {
  owner = null;
  // Prevent a deflected stick from immediately overriding the STOP button.
  // The next centered sample arms the gamepad again.
  stickReady = false;
  send("stop");
}

connect.onclick = async () => {
  connect.disabled = true;
  if (link) {
    link.closing = true;
    controls(false);
    statusLine.textContent = "Stopping…";
    stop();
    return;
  }
  statusLine.textContent = "Select your micro:bit…";
  let session;
  try {
    // Chrome requires a user gesture to open its Bluetooth chooser.
    // The filters are alternatives. A board may advertise its name without
    // listing UART, so request access to that service explicitly as well.
    const device = await navigator.bluetooth.requestDevice({
      filters: [{namePrefix:"BBC micro:bit"}, {namePrefix:"micro:bit"}, {services:[serviceId]}],
      optionalServices: [serviceId]
    });
    session = link = {device, pending: []};
    session.lost = () => closeLink(session, "Connection lost. Check the robot before reconnecting.");
    device.addEventListener("gattserverdisconnected", session.lost);
    statusLine.textContent = "Connecting…";
    // This GATT server is the board, separate from the local HTTP server.
    // Discover the writable endpoint again on every new connection.
    const server = await device.gatt.connect();
    const service = await server.getPrimaryService(serviceId);
    const rx = await service.getCharacteristic(receiveId);
    if (!rx.properties.writeWithoutResponse && !rx.properties.write)
      throw new Error("The micro:bit UART characteristic is read-only.");
    // The board may disconnect during discovery or the initial write.
    // Check session identity after each before exposing the controls.
    if (link !== session) return;
    session.rx = rx;
    await send("stop");
    if (link !== session) return;
    statusLine.textContent = "Connected to " + (device.name || "micro:bit");
    controls(true);
    connect.disabled = false;
  } catch (error) {
    if (session) closeLink(session, "Check Bluetooth UART and pairing. " + error.message);
    else {
      statusLine.textContent = error.name === "NotFoundError" ? "No device selected" : error.message;
      connect.disabled = false;
    }
  }
};
if (!navigator.bluetooth) {
  connect.disabled = true;
  statusLine.textContent = "Open http://127.0.0.1:8765 in Chrome with Bluetooth enabled.";
}

function move(source, direction) {
  // Keep the first active input in control until release. STOP bypasses
  // this check so a second finger or the keyboard can always request it.
  if (!link || connect.disabled || document.hidden || (owner !== null && owner !== source)) return;
  owner = source;
  send(direction);
}
for (const button of buttons) {
  button.oncontextmenu = event => event.preventDefault();
  button.onpointerdown = event => {
    if (event.button !== 0) return;
    if (button.id === "stop") return stop();
    // Capture keeps release and cancellation events routed to this button
    // even if the finger or mouse moves outside its bounds.
    button.setPointerCapture(event.pointerId);
    move(event.pointerId, button.id);
  };
  button.onpointerup = button.onpointercancel = button.onlostpointercapture = event => {
    if (owner === event.pointerId) stop();
  };
  button.onpointermove = event => {
    // Capture fixes the event target, so hit-test the actual coordinates.
    // Sliding off a direction stops movement instead of switching directions.
    if (owner === event.pointerId && document.elementFromPoint(event.clientX, event.clientY) !== button) stop();
  };
}
// Pointer presses already stop on pointerdown. Handle keyboard-generated
// clicks (detail zero) on the focused STOP button as well.
document.querySelector("#stop").onclick = event => { if (event.detail === 0) stop(); };
const keys = {KeyW:"w", KeyA:"a", KeyS:"s", KeyD:"d"};
window.onkeydown = event => {
  if (!link || event.repeat || event.altKey || event.ctrlKey || event.metaKey) return;
  if (event.code === "Space" || event.code === "Escape") {
    event.preventDefault();
    stop();
  } else if (keys[event.code]) move(event.code, keys[event.code]);
};
window.onkeyup = event => { if (owner === event.code) stop(); };
// Switching apps can interrupt a press before its release event arrives.
// These stops are best effort because Android may suspend Chrome.
window.onblur = window.onpagehide = () => { if (link?.rx) stop(); };
document.onvisibilitychange = () => { if (document.hidden && link?.rx) stop(); };

// Require a centered standard left stick before allowing gamepad movement.
let lastDirection = null;
function pollStick() {
  // Schedule the next frame before early returns so a newly paired
  // controller can be detected without reloading the page.
  requestAnimationFrame(pollStick);
  if (!link || connect.disabled || !document.hasFocus() || !navigator.getGamepads) return;
  const pad = Array.from(navigator.getGamepads()).find(p => p?.mapping === "standard");
  if (!pad) {
    if (owner === "stick") stop();
    stickReady = false;
    return;
  }
  // Standard left-stick axes range from -1 to 1, with negative Y pointing
  // forward. Ignore small offsets near the center to tolerate stick drift.
  const [x, y] = pad.axes;
  if (Math.max(Math.abs(x), Math.abs(y)) < 0.2) {
    if (owner === "stick") stop();
    stickReady = true;
  } else if (stickReady && (owner === null || owner === "stick")) {
    // The robot accepts one direction at a time. Use the larger deflection,
    // favor vertical on ties, and avoid resending the same command each frame.
    const direction = Math.abs(y) >= Math.abs(x) ? (y < 0 ? "w" : "s") : (x < 0 ? "a" : "d");
    if (owner !== "stick" || direction !== lastDirection) move("stick", direction);
    lastDirection = direction;
  }
}
window.ongamepaddisconnected = () => { if (owner === "stick") stop(); };
pollStick();
</script>
</html>""".encode("utf-8")


class ControllerPage(BaseHTTPRequestHandler):
    def do_GET(self):
        # Serve only these two resources. Never use the requested URL as a
        # filesystem path or expose the rest of the GitSync checkout.
        if self.path == "/":
            data, mime = PAGE, "text/html; charset=utf-8"
        elif self.path == "/sky.gif":
            try:
                data = Path(__file__).with_name("your_image.gif").read_bytes()
            except OSError:
                # An absent or unreadable image leaves the CSS gradient in
                # place. The controller does not depend on the artwork.
                self.send_response(204)
                self.end_headers()
                return
            mime = "image/gif"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    # Listen only on this tablet. Chrome treats the loopback address as a
    # trustworthy origin for Web Bluetooth even though the page uses HTTP.
    # Threading lets Chrome open multiple connections for page resources.
    with ThreadingHTTPServer(("127.0.0.1", 8765), ControllerPage) as server:
        print("Open http://127.0.0.1:8765 in Chrome on this tablet.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
