"""Control a micro:bit with the mouse, keyboard, or an optional gamepad."""

import asyncio
import os
import sys
from pathlib import Path

import pygame
from bleak import BleakClient, BleakScanner

try:
    from evdev import InputDevice, ecodes
except ImportError:
    InputDevice = None
    ecodes = None


UART_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
GAMEPAD_PATH = "/dev/input/event5"
DEAD_ZONE = 0.2
FRAME_RATE = 60

KEYBOARD_COMMANDS = {
    pygame.K_w: "w",
    pygame.K_a: "a",
    pygame.K_s: "s",
    pygame.K_d: "d",
    pygame.K_SPACE: "stop",
}

# Each row gives the command, label, and position relative to the screen center.
BUTTON_LAYOUT = (
    ("w", "forward", 0, -60),
    ("s", "bacward", 0, 60),
    ("d", "right", 200, 80),
    ("a", "left", -200, 80),
    ("stop", "stop", -200, 180),
)


def open_display():
    if sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

    pygame.display.init()
    pygame.font.init()

    flags = pygame.FULLSCREEN
    if pygame.display.get_driver().lower() == "kmsdrm":
        os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
        flags |= pygame.SCALED

    screen_size = pygame.display.get_desktop_sizes()[0]
    screen = pygame.display.set_mode(screen_size, flags)
    pygame.display.set_caption("controll buttons")
    return screen


def make_buttons(center):
    font = pygame.font.Font(None, 40)
    center_x, center_y = center
    buttons = {}
    for command, label, offset_x, offset_y in BUTTON_LAYOUT:
        rect = pygame.Rect(0, 0, 200, 80)
        rect.center = (center_x + offset_x, center_y + offset_y)
        text = font.render(label, True, (255, 255, 255))
        buttons[command] = (rect, text)
    return buttons


def draw_buttons(screen, buttons, active_command):
    mouse_pos = pygame.mouse.get_pos()
    for command, (rect, text) in buttons.items():
        if command == "w":
            color, hover_color = (70, 130, 180), (100, 160, 210)
        else:
            color, hover_color = (70, 180, 130), (100, 210, 160)

        pressed = command == active_command
        if pressed:
            color = (30, 80, 55)
        elif rect.collidepoint(mouse_pos):
            color = hover_color

        pygame.draw.rect(screen, color, rect, border_radius=10)
        text_rect = text.get_rect(center=rect.center)
        if pressed:
            pygame.draw.rect(screen, (255, 220, 0), rect, width=5, border_radius=10)
            text_rect.y += 3
        screen.blit(text, text_rect)


def open_gamepad():
    if InputDevice is None:
        print("Gamepad unavailable: evdev is not installed. Continuing with mouse and keyboard.")
        return None, {}

    gamepad = None
    axis_info = {}
    try:
        gamepad = InputDevice(GAMEPAD_PATH)
        for axis in (ecodes.ABS_X, ecodes.ABS_Y):
            info = gamepad.absinfo(axis)
            if info is None or info.max <= info.min:
                raise ValueError("device does not expose usable left-stick axes")
            axis_info[axis] = info
    except (OSError, ValueError) as error:
        if gamepad is not None:
            gamepad.close()
        print(f"Gamepad unavailable: {error}. Continuing with mouse and keyboard.")
        return None, {}

    print(f"Gamepad connected: {gamepad.name} ({gamepad.path})")
    return gamepad, axis_info


def read_gamepad(gamepad, axis_info, stick):
    stick_changed = False
    try:
        for event in gamepad.read():
            if event.type == ecodes.EV_ABS and event.code in axis_info:
                info = axis_info[event.code]
                # Scale the device's raw value to the range -1 to 1.
                position = 2 * (event.value - info.min) / (info.max - info.min) - 1
                stick[event.code] = max(-1.0, min(1.0, position))
                stick_changed = True
    except BlockingIOError:
        pass  # No more events are ready this frame.

    if not stick_changed:
        return None

    x = stick[ecodes.ABS_X]
    y = stick[ecodes.ABS_Y]
    if max(abs(x), abs(y)) < DEAD_ZONE:
        return "stop"
    if abs(y) >= abs(x):
        return "w" if y < 0 else "s"
    return "a" if x < 0 else "d"


async def run_controls(client):
    gamepad, axis_info = open_gamepad()
    stick = {axis: 0.0 for axis in axis_info}

    try:
        screen = open_display()
        center = screen.get_rect().center
        image_path = Path(__file__).with_name("your_image.gif")
        background = pygame.image.load(str(image_path)).convert_alpha()
        background_rect = background.get_rect(center=center)
        buttons = make_buttons(center)

        active_command = None
        last_sent_command = None
        running = True
        while running:
            if gamepad is not None:
                try:
                    stick_command = read_gamepad(gamepad, axis_info, stick)
                except OSError as error:
                    print(f"Gamepad disconnected: {error}")
                    gamepad.close()
                    gamepad = None
                    stick_command = "stop"
                if stick_command is not None:
                    active_command = stick_command

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        running = False
                    elif event.key in KEYBOARD_COMMANDS:
                        active_command = KEYBOARD_COMMANDS[event.key]
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    for command, (rect, _text) in buttons.items():
                        if rect.collidepoint(event.pos):
                            active_command = command
                            break

            screen.fill((255, 255, 255))
            screen.blit(background, background_rect)
            draw_buttons(screen, buttons, active_command)
            pygame.display.flip()

            if active_command is not None and active_command != last_sent_command:
                message = (active_command + "#").encode("utf-8")
                await client.write_gatt_char(UART_TX, message, response=False)
                print("Sent:", active_command)
                last_sent_command = active_command

            await asyncio.sleep(1 / FRAME_RATE)
    finally:
        if gamepad is not None:
            gamepad.close()
        pygame.quit()


async def main():
    print("Searching...")
    device = await BleakScanner.find_device_by_filter(
        lambda device, _advertisement: "micro" in (device.name or "").lower(),
        timeout=20,
    )
    if device is None:
        print("Micro:bit not found!")
        return

    async with BleakClient(device) as client:
        print("Connected!")
        print("\nBluetooth services:")
        for service in client.services:
            print("SERVICE:", service.uuid)
            for characteristic in service.characteristics:
                print("  CHARACTERISTIC:", characteristic.uuid)
                print("  PROPERTIES:", characteristic.properties)

        await run_controls(client)


if __name__ == "__main__":
    asyncio.run(main())
