
import asyncio
import os
import sys
from pathlib import Path
from bleak import BleakScanner, BleakClient

UART_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

async def main():
    print("Searching...")

    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "micro" in (d.name or "").lower(),
        timeout=20
    )

    if not device:
        print("Micro:bit not found!")
        return

    async with BleakClient(device) as client:
        print("Connected!")
        print("\nBluetooth services:")

        for service in client.services:
            print("SERVICE:", service.uuid)

            for char in service.characteristics:
                print("  CHARACTERISTIC:", char.uuid)
                print("  PROPERTIES:", char.properties)

        if sys.platform.startswith("linux") and not (os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")):
            os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

        import pygame

        # The gamepad and its evdev dependency are optional.
        gamepad = None
        axis_info = {}
        try:
            from evdev import InputDevice, ecodes

            gamepad = InputDevice("/dev/input/event5")
            axis_info = {axis: gamepad.absinfo(axis) for axis in (ecodes.ABS_X, ecodes.ABS_Y)}
            if any(info is None or info.max <= info.min for info in axis_info.values()):
                raise ValueError("device does not expose usable left-stick axes")
            print(f"Gamepad connected: {gamepad.name} ({gamepad.path})")
        except (ImportError, OSError, ValueError) as error:
            if gamepad is not None:
                gamepad.close()
                gamepad = None
            axis_info = {}
            print(f"Gamepad unavailable: {error}. Continuing with mouse controls.")

        # Initialize only the modules we use (no audio).
        pygame.display.init()
        pygame.font.init()

        # Use the full screen at its native resolution.
        flags = pygame.FULLSCREEN
        if pygame.display.get_driver().lower() == "kmsdrm":
            os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
            flags |= pygame.SCALED
        screen_width, screen_height = pygame.display.get_desktop_sizes()[0]
        screen = pygame.display.set_mode((screen_width, screen_height), flags)
        pygame.display.set_caption("controll buttons")

        # Load images from the script directory.
        image_dir = Path(__file__).resolve().parent
        main_image = pygame.image.load(str(image_dir / "your_image.gif")).convert_alpha()
        image_a = pygame.image.load(str(image_dir / "your_image.jpg")).convert_alpha()
        image_b = pygame.image.load(str(image_dir / "your_image.png")).convert_alpha()

        # Center all images
        main_image_rect = main_image.get_rect(center=(screen_width // 2, screen_height // 2))
        image_a_rect = image_a.get_rect(center=(screen_width // 2, screen_height // 2))
        image_b_rect = image_b.get_rect(center=(screen_width // 2, screen_height // 2))

        # Button 1 -> shows image_a
        button1_rect = pygame.Rect(screen_width // 2 - 100, screen_height // 2 - 100 + 40, 200, 80)
        button1_color = (70, 130, 180)
        button1_hover = (100, 160, 210)

        # Button 2 -> shows image_b
        button2_rect = pygame.Rect(screen_width // 2 - 100, screen_height // 2 + 100 - 40, 200, 80)
        button2_color = (70, 180, 130)
        button2_hover = (100, 210, 160)

        button3_rect = pygame.Rect(screen_width // 2 - 100 + 200, screen_height // 2 + 40, 200, 80)
        button3_color = (70, 180, 130)
        button3_hover = (100, 210, 160)

        button4_rect = pygame.Rect(screen_width // 2 - 100 - 200, screen_height // 2 + 40, 200, 80)
        button4_color = (70, 180, 130)
        button4_hover = (100, 210, 160)

        button5_rect = pygame.Rect(screen_width // 2 - 100 - 200, screen_height // 2 + 100 + 40, 200, 80)
        button5_color = (70, 180, 130)
        button5_hover = (100, 210, 160)

        # Back button -> returns to main

        font = pygame.font.Font(None, 40)
        button1_text = font.render("forward", True, (255, 255, 255))
        button1_text_rect = button1_text.get_rect(center=button1_rect.center)

        button2_text = font.render("bacward", True, (255, 255, 255))
        button2_text_rect = button2_text.get_rect(center=button2_rect.center)

        button3_text = font.render("right", True, (255, 255, 255))
        button3_text_rect = button3_text.get_rect(center=button3_rect.center)
        
        button4_text = font.render("left", True, (255, 255, 255))
        button4_text_rect = button4_text.get_rect(center=button4_rect.center)

        button5_text = font.render("stop", True, (255, 255, 255))
        button5_text_rect = button5_text.get_rect(center=button5_rect.center)

        # Which screen is currently showing
        current_screen = "main"  # "main", "a", or "b"

        running = True
        message = "fisk"
        message2 = "fisk"
        stick = {axis: 0.0 for axis in axis_info}
        dead_zone = 0.2
        keyboard_commands = {
            pygame.K_w: "w", pygame.K_a: "a", pygame.K_s: "s",
            pygame.K_d: "d", pygame.K_SPACE: "stop",
        }
        while running:
            mouse_pos = pygame.mouse.get_pos()
            stick_changed = False
            if gamepad is not None:
                try:
                    for input_event in gamepad.read():
                        if input_event.type == ecodes.EV_ABS and input_event.code in axis_info:
                            info = axis_info[input_event.code]
                            stick[input_event.code] = max(-1.0, min(1.0,
                                2 * (input_event.value - info.min) / (info.max - info.min) - 1))
                            stick_changed = True
                except BlockingIOError:
                    pass
                except OSError as error:
                    print(f"Gamepad disconnected: {error}")
                    gamepad.close()
                    gamepad = None
                    stick_changed = False
                    message = "stop"

            if stick_changed:
                x, y = stick[ecodes.ABS_X], stick[ecodes.ABS_Y]
                if max(abs(x), abs(y)) < dead_zone:
                    message = "stop"
                elif abs(y) >= abs(x):
                    message = "w" if y < 0 else "s"
                else:
                    message = "a" if x < 0 else "d"

            for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False
                    if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                        running = False
                    if event.type == pygame.KEYDOWN and event.key in keyboard_commands:
                        message = keyboard_commands[event.key]
                    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                            if button1_rect.collidepoint(mouse_pos):
                                    message = "w"
                            elif button2_rect.collidepoint(mouse_pos):
                                    message = "s"
                            elif button3_rect.collidepoint(mouse_pos):
                                    message = "d"
                            elif button4_rect.collidepoint(mouse_pos):
                                    message = "a"
                            elif button5_rect.collidepoint(mouse_pos):
                                    message = "stop"
                            
            
            screen.fill((255, 255, 255))
            
            if current_screen == "main":
                    screen.blit(main_image, main_image_rect)
            
                    buttons = (
                        ("w", button1_rect, button1_color, button1_hover, button1_text, button1_text_rect),
                        ("s", button2_rect, button2_color, button2_hover, button2_text, button2_text_rect),
                        ("d", button3_rect, button3_color, button3_hover, button3_text, button3_text_rect),
                        ("a", button4_rect, button4_color, button4_hover, button4_text, button4_text_rect),
                        ("stop", button5_rect, button5_color, button5_hover, button5_text, button5_text_rect),
                    )
                    for command, rect, normal, hover, text, text_rect in buttons:
                        pressed = message == command
                        color = (30, 80, 55) if pressed else (hover if rect.collidepoint(mouse_pos) else normal)
                        pygame.draw.rect(screen, color, rect, border_radius=10)
                        if pressed:
                            pygame.draw.rect(screen, (255, 220, 0), rect, width=5, border_radius=10)
                        screen.blit(text, text_rect.move(0, 3) if pressed else text_rect)
            
            pygame.display.flip()
            await asyncio.sleep(1 / 60)

            if message != message2:
                await client.write_gatt_char(
                    UART_TX,
                    (message + "#").encode("utf-8"),
                    response=False
                )
                print("Sent:", message)
                message2 = message

        if gamepad is not None:
            gamepad.close()
        pygame.quit()

asyncio.run(main())
