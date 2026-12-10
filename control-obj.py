"""Control a micro:bit with the mouse, keyboard, or an optional gamepad."""

from __future__ import annotations

import asyncio
import os
import sys
from dataclasses import dataclass
from pathlib import Path

import pygame
from bleak import BleakClient, BleakScanner

try:
    import evdev
except ImportError:
    evdev = None


UART_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
GAMEPAD_PATH = "/dev/input/event5"
STICK_DEAD_ZONE = 0.2
FRAME_RATE = 60
KEYBOARD_COMMANDS = {
    pygame.K_w: "w",
    pygame.K_a: "a",
    pygame.K_s: "s",
    pygame.K_d: "d",
    pygame.K_SPACE: "stop",
}


@dataclass
class Button:
    command: str
    rect: pygame.Rect
    label: pygame.Surface
    color: tuple[int, int, int]
    hover_color: tuple[int, int, int]

    def draw(self, screen: pygame.Surface, mouse_pos: tuple[int, int], pressed: bool) -> None:
        color = self.hover_color if self.rect.collidepoint(mouse_pos) else self.color
        if pressed:
            color = (30, 80, 55)

        pygame.draw.rect(screen, color, self.rect, border_radius=10)
        label_rect = self.label.get_rect(center=self.rect.center)
        if pressed:
            pygame.draw.rect(screen, (255, 220, 0), self.rect, width=5, border_radius=10)
            label_rect.y += 3
        screen.blit(self.label, label_rect)


class Gamepad:
    def __init__(self, device: evdev.InputDevice) -> None:
        self.device = device
        self.axes = {}
        for axis in (evdev.ecodes.ABS_X, evdev.ecodes.ABS_Y):
            info = device.absinfo(axis)
            if info is None or info.max <= info.min:
                raise ValueError("device does not expose usable left-stick axes")
            self.axes[axis] = info
        self.position = dict.fromkeys(self.axes, 0.0)

    def read_command(self) -> str | None:
        """Read pending events without blocking. Return None if the stick did not move."""
        stick_changed = False
        try:
            for event in self.device.read():
                if event.type == evdev.ecodes.EV_ABS and event.code in self.axes:
                    info = self.axes[event.code]
                    position = 2 * (event.value - info.min) / (info.max - info.min) - 1
                    self.position[event.code] = max(-1.0, min(1.0, position))
                    stick_changed = True
        except BlockingIOError:
            pass

        if not stick_changed:
            return None

        x = self.position[evdev.ecodes.ABS_X]
        y = self.position[evdev.ecodes.ABS_Y]
        if max(abs(x), abs(y)) < STICK_DEAD_ZONE:
            return "stop"
        if abs(y) >= abs(x):
            return "w" if y < 0 else "s"
        return "a" if x < 0 else "d"

    def close(self) -> None:
        self.device.close()


def open_gamepad() -> Gamepad | None:
    if evdev is None:
        print("Gamepad unavailable: evdev is not installed. Continuing with mouse and keyboard.")
        return None

    device = None
    try:
        device = evdev.InputDevice(GAMEPAD_PATH)
        gamepad = Gamepad(device)
    except (OSError, ValueError) as error:
        if device is not None:
            device.close()
        print(f"Gamepad unavailable: {error}. Continuing with mouse and keyboard.")
        return None

    print(f"Gamepad connected: {device.name} ({device.path})")
    return gamepad


def open_display() -> pygame.Surface:
    if sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
        os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

    pygame.display.init()
    pygame.font.init()
    flags = pygame.FULLSCREEN
    if pygame.display.get_driver().lower() == "kmsdrm":
        os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
        flags |= pygame.SCALED

    screen = pygame.display.set_mode(pygame.display.get_desktop_sizes()[0], flags)
    pygame.display.set_caption("controll buttons")
    return screen


def create_buttons(center: tuple[int, int]) -> list[Button]:
    font = pygame.font.Font(None, 40)
    center_x, center_y = center
    # Commands, labels, and button center offsets from the center of the screen.
    layout = (
        ("w", "forward", 0, -60),
        ("s", "bacward", 0, 60),
        ("d", "right", 200, 80),
        ("a", "left", -200, 80),
        ("stop", "stop", -200, 180),
    )
    buttons = []
    for command, label, offset_x, offset_y in layout:
        rect = pygame.Rect(0, 0, 200, 80)
        rect.center = (center_x + offset_x, center_y + offset_y)
        text = font.render(label, True, (255, 255, 255))
        if command == "w":
            color, hover_color = (70, 130, 180), (100, 160, 210)
        else:
            color, hover_color = (70, 180, 130), (100, 210, 160)
        buttons.append(Button(command, rect, text, color, hover_color))
    return buttons


async def run_controls(client: BleakClient) -> None:
    gamepad = open_gamepad()
    try:
        screen = open_display()
        center = screen.get_rect().center
        image_path = Path(__file__).with_name("your_image.gif")
        background = pygame.image.load(str(image_path)).convert_alpha()
        background_rect = background.get_rect(center=center)
        buttons = create_buttons(center)

        active_command = None
        last_sent_command = None
        running = True
        while running:
            if gamepad is not None:
                try:
                    stick_command = gamepad.read_command()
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
                    for button in buttons:
                        if button.rect.collidepoint(event.pos):
                            active_command = button.command
                            break

            screen.fill((255, 255, 255))
            screen.blit(background, background_rect)
            mouse_pos = pygame.mouse.get_pos()
            for button in buttons:
                button.draw(screen, mouse_pos, pressed=button.command == active_command)
            pygame.display.flip()

            if active_command is not None and active_command != last_sent_command:
                await client.write_gatt_char(UART_TX, f"{active_command}#".encode(), response=False)
                print("Sent:", active_command)
                last_sent_command = active_command

            await asyncio.sleep(1 / FRAME_RATE)
    finally:
        if gamepad is not None:
            gamepad.close()
        pygame.quit()


async def main() -> None:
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
