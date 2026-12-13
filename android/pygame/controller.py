"""Pygame micro:bit remote for Android 13. See README.md in this folder."""

import select
import socket
import time
from pathlib import Path

import pygame


BRIDGE = ("127.0.0.1", 18765)
KEYS = {
    pygame.K_w: "w", pygame.K_a: "a", pygame.K_s: "s",
    pygame.K_d: "d", pygame.K_SPACE: "stop",
}
BACK = (pygame.K_ESCAPE, getattr(pygame, "K_AC_BACK", pygame.K_ESCAPE))
PAUSE = {pygame.WINDOWFOCUSLOST, pygame.WINDOWMINIMIZED, pygame.WINDOWHIDDEN,
         getattr(pygame, "APP_WILLENTERBACKGROUND", -1)}


def connect(pin):
    # The companion is already connected to the board. It accepts one local
    # controller per session. Only the five original commands reach the robot.
    client = socket.create_connection(BRIDGE, timeout=1)
    try:
        client.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        client.sendall((pin + "#").encode("ascii"))
        if client.recv(1) != b"Y":
            raise ValueError("Wrong code. Check Dillis BLE.")
        return client
    except Exception:
        client.close()
        raise


def stick_command(x, y, dead_zone=0.2):
    if max(abs(x), abs(y)) < dead_zone:
        return "stop"
    if abs(y) >= abs(x):
        return "w" if y < 0 else "s"
    return "a" if x < 0 else "d"


def layout(screen, image, driving):
    """Scale the original button layout to the actual SDL surface."""
    width, height = screen.get_size()
    background = pygame.Surface((width, height)).convert()
    background.fill((51, 54, 90))
    if image is not None:
        scale = max(width / image.get_width(), height / image.get_height())
        size = (round(image.get_width() * scale), round(image.get_height() * scale))
        scaled = pygame.transform.scale(image, size)
        background.blit(scaled, scaled.get_rect(center=(width // 2, height // 2)))

    # The same grid doubles as a keypad, so the Android soft keyboard is optional.
    rows = (("", "w", ""), ("a", "s", "d"), ("stop", "", "")) if driving else (
        ("1", "2", "3"), ("4", "5", "6"), ("7", "8", "9"), ("Clear", "0", "Demo"))
    labels = {"w": "forward", "a": "left", "s": "backward", "d": "right", "stop": "stop"}
    dx, dy = min(width // 3, height * 3 // 8), min(height * 3 // 16, width // 5)
    font = pygame.font.Font(None, max(16, min(dx // 5, dy // 2)))
    buttons = {}
    for row, line in enumerate(rows):
        for col, command in enumerate(line):
            if not command:
                continue
            rect = pygame.Rect(0, 0, dx * 9 // 10, dy * 4 // 5)
            rect.center = (width // 2 + (col - 1) * dx,
                           height * 11 // 20 + (2 * row + 1 - len(rows)) * dy // 2)
            text = font.render(labels.get(command, command), True, "white")
            buttons[command] = rect, text
    return background, buttons, pygame.font.Font(None, max(16, min(width // 21, height // 14)))


def draw(screen, view, status, message):
    background, buttons, font = view
    screen.blit(background, (0, 0))
    title = font.render(status, True, "white")
    if title.get_width() > screen.get_width() * .95:
        width = int(screen.get_width() * .95)
        title = pygame.transform.smoothscale(title, (width, title.get_height() * width // title.get_width()))
    title_rect = title.get_rect(center=(screen.get_width() // 2, screen.get_height() // 13))
    pygame.draw.rect(screen, (32, 34, 64), title_rect.inflate(24, 12), border_radius=10)
    screen.blit(title, title_rect)
    for command, (rect, text) in buttons.items():
        pressed = message == command
        color = (70, 130, 180) if command == "w" or command.isdigit() else (70, 180, 130)
        if command == "stop":
            color = (185, 50, 65)
        pygame.draw.rect(screen, (30, 80, 55) if pressed else color, rect, border_radius=10)
        if pressed:
            pygame.draw.rect(screen, (255, 220, 0), rect, width=5, border_radius=10)
        screen.blit(text, text.get_rect(center=rect.center).move(0, 3 if pressed else 0))
    pygame.display.flip()


def main():
    pygame.display.init()
    pygame.font.init()
    try:
        pygame.joystick.init()
    except pygame.error as error:
        print("Gamepad unavailable:", error)
    screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    pygame.display.set_caption("micro:bit remote")
    clock = pygame.time.Clock()
    try:
        # Prefer an optional local override, then use the project's original GIF.
        folder = Path(__file__).resolve().parent
        path = folder / "your_image.gif"
        if not path.is_file():
            path = folder.parent.parent / "your_image.gif"
        image = pygame.image.load(str(path)).convert()
    except (OSError, pygame.error):
        image = None  # The controls work without the optional background.

    client = gamepad = owner = None
    driving = stick_ready = False
    view = layout(screen, image, driving)
    pin = ""
    prompt = "Enter the 4-digit Dillis BLE code"
    status = prompt
    message = previous = "stop"
    last_send = 0
    try:
        while True:
            if screen.get_size() != view[0].get_size():
                owner, message, stick_ready = None, "stop", False
                view = layout(screen, image, driving)
            buttons = view[1]
            for event in pygame.event.get():
                if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key in BACK):
                    return
                if event.type in PAUSE and driving:
                    # The OS can suspend Pygame before it receives the release.
                    return
                if event.type == pygame.JOYDEVICEADDED and gamepad is None and pygame.joystick.get_init():
                    try:
                        pad = pygame.joystick.Joystick(event.device_index)
                        if pad.get_numaxes() >= 2:
                            gamepad = pad
                    except pygame.error:
                        pass
                if (event.type == pygame.JOYDEVICEREMOVED and gamepad is not None
                        and event.instance_id == gamepad.get_instance_id()):
                    gamepad = None
                    owner, message, stick_ready = None, "stop", False

                # Ignore the synthetic mouse event SDL also generates for a finger.
                command = source = pos = None
                released = moving = False
                if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
                    source = ("finger", event.finger_id)
                    pos = (int(event.x * screen.get_width()), int(event.y * screen.get_height()))
                    released = event.type == pygame.FINGERUP
                    moving = event.type == pygame.FINGERMOTION
                elif event.type in (pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP, pygame.MOUSEMOTION):
                    if getattr(event, "touch", False) or getattr(event, "button", 1) != 1:
                        continue
                    source, pos = "mouse", event.pos
                    released = event.type == pygame.MOUSEBUTTONUP
                    moving = event.type == pygame.MOUSEMOTION
                elif event.type in (pygame.KEYDOWN, pygame.KEYUP):
                    source = ("key", event.key)
                    released = event.type == pygame.KEYUP
                    command = KEYS.get(event.key) if driving else getattr(event, "unicode", "")
                else:
                    continue

                if pos is not None:
                    command = next((key for key, (rect, _) in buttons.items() if rect.collidepoint(pos)), None)
                if released or moving:
                    if owner == source and (released or command != message):
                        owner, message, stick_ready = None, "stop", False
                    continue

                if not driving:
                    if command == "Clear":
                        pin, status = "", prompt
                    elif command and command.isascii() and command.isdigit():
                        pin += command
                        status = "Code   " + "*" * len(pin)
                    if len(pin) == 4 or command == "Demo":
                        if command != "Demo":
                            try:
                                client = connect(pin)
                            except ValueError as error:
                                status = str(error)
                            except OSError:
                                status = "Open Dillis BLE and connect the board first"
                            pin = ""
                            if client is None:
                                continue
                        driving = True
                        status = "Connected - hold to move" if client else "DEMO - no Bluetooth"
                        view = layout(screen, image, driving)
                        break  # Never interpret queued keypad taps as movement.
                elif command == "stop":
                    owner, message, stick_ready = None, "stop", False
                    previous = None  # Always send an explicit STOP press.
                elif command in buttons and owner is None:
                    owner, message = source, command

            if driving and gamepad is not None:
                try:
                    direction = stick_command(gamepad.get_axis(0), gamepad.get_axis(1))
                    if direction == "stop":
                        stick_ready = True
                        if owner == "stick":
                            owner, message = None, "stop"
                    elif stick_ready and owner in (None, "stick"):
                        owner, message = "stick", direction
                except pygame.error:
                    gamepad = None
                    owner, message, stick_ready = None, "stop", False

            if client is not None:
                # The companion closes the socket on BLE loss. A local heartbeat
                # lets it stop the robot if Android freezes this process.
                try:
                    if select.select([client], [], [], 0)[0]:
                        raise ConnectionError("Link closed")
                    now = time.monotonic()
                    if message != previous or now - last_send >= 0.35:
                        packet = message + "#" if message != previous else ".#"
                        client.sendall(packet.encode("ascii"))
                        last_send = now
                except OSError:
                    client.close()
                    client = owner = None
                    driving = stick_ready = False
                    message = "stop"
                    status = "Link lost - check robot and reconnect in Dillis BLE"
                    view = layout(screen, image, driving)
            previous = message
            draw(screen, view, status, message if driving else None)
            clock.tick(60)
    finally:
        if client is not None:
            try:
                client.sendall(b"stop#")
            except OSError:
                pass
            client.close()
        pygame.quit()


if __name__ == "__main__":
    main()
