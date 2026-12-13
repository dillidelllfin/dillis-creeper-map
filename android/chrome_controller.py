"""Run in Pydroid 3, then open http://127.0.0.1:8765 in Chrome on the same tablet.

Keep your_image.gif beside this script for the original background (optional).
Chrome handles Bluetooth directly. Python only serves the local control page.
"""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


PAGE = r"""<!doctype html>
<html lang="en">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>micro:bit remote</title>
<link rel="icon" href="data:,">
<style>
  * { box-sizing: border-box }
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
  button {
    color: inherit; background: #2a2d56; border: 2px solid #b8bef7; border-radius: 18px;
    font: bold clamp(13px, 2.5vmin, 21px) system-ui; cursor: pointer;
    touch-action: none; -webkit-tap-highlight-color: transparent;
  }
  #connect { margin-left: auto; padding: 12px 20px; background: #99f3d5; color: #162842; border: none; border-radius: 12px }
  .ready #connect { background: #e1e3ff }
  main {
    place-self: center; display: grid; gap: clamp(9px, 2vmin, 18px);
    grid-template: ". w ." 1fr "a stop d" 1fr ". s ." 1fr / 1fr 1fr 1fr;
    width: min(94vw, 92dvh, 620px); height: min(88vw, 100dvh - 164px, 540px);
  }
  main button {
    display: grid; justify-items: center; align-content: center; gap: 4px;
    box-shadow: 0 6px #191934, inset 0 4px #ffffff20; padding: 0;
  }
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
const serviceId = "6e400001-b5a3-f393-e0a9-e50e24dcca9e";
const receiveId = "6e400003-b5a3-f393-e0a9-e50e24dcca9e";
const connect = document.querySelector("#connect");
const statusLine = document.querySelector("#status");
const buttons = document.querySelectorAll("main button");
const encoder = new TextEncoder();
let link = null, owner = null, stickReady = false;

function controls(enabled) {
  document.body.classList.toggle("ready", enabled);
  for (const button of buttons) button.disabled = !enabled;
  connect.textContent = enabled ? "Disconnect" : "Connect";
}

function closeLink(session, message) {
  if (link !== session) return;
  link = null;
  owner = null;
  stickReady = false;
  controls(false);
  connect.disabled = false;
  statusLine.textContent = message;
  for (const button of buttons) button.classList.remove("active");
  session.device.removeEventListener("gattserverdisconnected", session.lost);
  if (session.device.gatt.connected) session.device.gatt.disconnect();
}

// Serialize GATT writes. A stop cancels any motion still waiting to be sent.
async function send(command) {
  const session = link;
  if (!session?.rx) return;
  if (command === "stop") session.pending.length = 0;
  if (session.pending.at(-1) !== command) session.pending.push(command);
  for (const button of buttons)
    button.classList.toggle("active", button.id === command && command !== "stop");
  if (session.busy) return;
  session.busy = true;
  try {
    while (link === session && session.pending.length) {
      const data = encoder.encode(session.pending.shift() + "#");
      if (session.rx.properties.writeWithoutResponse)
        await session.rx.writeValueWithoutResponse(data);
      else
        await session.rx.writeValueWithResponse(data);
    }
    if (session.closing) closeLink(session, "Disconnected");
  } catch (error) {
    closeLink(session, "Write failed. Check the robot and reconnect. " + error.message);
  } finally {
    session.busy = false;
  }
}

function stop() {
  owner = null;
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
    const device = await navigator.bluetooth.requestDevice({
      filters: [{namePrefix:"BBC micro:bit"}, {namePrefix:"micro:bit"}, {services:[serviceId]}],
      optionalServices: [serviceId]
    });
    session = link = {device, pending: []};
    session.lost = () => closeLink(session, "Connection lost. Check the robot before reconnecting.");
    device.addEventListener("gattserverdisconnected", session.lost);
    statusLine.textContent = "Connecting…";
    const server = await device.gatt.connect();
    const service = await server.getPrimaryService(serviceId);
    const rx = await service.getCharacteristic(receiveId);
    if (!rx.properties.writeWithoutResponse && !rx.properties.write)
      throw new Error("The micro:bit UART characteristic is read-only.");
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
  if (!link || connect.disabled || document.hidden || (owner !== null && owner !== source)) return;
  owner = source;
  send(direction);
}
for (const button of buttons) {
  button.oncontextmenu = event => event.preventDefault();
  button.onpointerdown = event => {
    if (event.button !== 0) return;
    if (button.id === "stop") return stop();
    button.setPointerCapture(event.pointerId);
    move(event.pointerId, button.id);
  };
  button.onpointerup = button.onpointercancel = button.onlostpointercapture = event => {
    if (owner === event.pointerId) stop();
  };
  button.onpointermove = event => {
    if (owner === event.pointerId && document.elementFromPoint(event.clientX, event.clientY) !== button) stop();
  };
}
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
window.onblur = window.onpagehide = () => { if (link?.rx) stop(); };
document.onvisibilitychange = () => { if (document.hidden && link?.rx) stop(); };

// Require a centered standard left stick before allowing gamepad movement.
let lastDirection = null;
function pollStick() {
  requestAnimationFrame(pollStick);
  if (!link || connect.disabled || !document.hasFocus() || !navigator.getGamepads) return;
  const pad = Array.from(navigator.getGamepads()).find(p => p?.mapping === "standard");
  if (!pad) {
    if (owner === "stick") stop();
    stickReady = false;
    return;
  }
  const [x, y] = pad.axes;
  if (Math.max(Math.abs(x), Math.abs(y)) < 0.2) {
    if (owner === "stick") stop();
    stickReady = true;
  } else if (stickReady && (owner === null || owner === "stick")) {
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
        if self.path == "/":
            data, mime = PAGE, "text/html; charset=utf-8"
        elif self.path == "/sky.gif":
            try:
                data = Path(__file__).with_name("your_image.gif").read_bytes()
            except OSError:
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
    with ThreadingHTTPServer(("127.0.0.1", 8765), ControllerPage) as server:
        print("Open http://127.0.0.1:8765 in Chrome on this tablet.", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
