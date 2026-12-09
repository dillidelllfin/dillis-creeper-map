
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
        while running:
            mouse_pos = pygame.mouse.get_pos()
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    running = False

                pos = None
                if event.type == pygame.FINGERDOWN:
                    width, height = screen.get_size()
                    pos = (
                        max(0, min(width - 1, int(event.x * width))),
                        max(0, min(height - 1, int(event.y * height))),
                    )
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    # Touch is handled above; ignore duplicate mouse events.
                    if not getattr(event, "touch", False):
                        pos = event.pos

                if pos is not None:
                    for rect, command in (
                        (button1_rect, "w"),
                        (button2_rect, "s"),
                        (button3_rect, "d"),
                        (button4_rect, "a"),
                        (button5_rect, "stop"),
                    ):
                        if rect.collidepoint(pos):
                            message = command
                            print("Pressed:", command, flush=True)
                            break

            screen.fill((255, 255, 255))
            
            if current_screen == "main":
                    screen.blit(main_image, main_image_rect)
            
                    color1 = button1_hover if button1_rect.collidepoint(mouse_pos) else button1_color
                    pygame.draw.rect(screen, color1, button1_rect, border_radius=10)
                    screen.blit(button1_text, button1_text_rect)
            
                    color2 = button2_hover if button2_rect.collidepoint(mouse_pos) else button2_color
                    pygame.draw.rect(screen, color2, button2_rect, border_radius=10)
                    screen.blit(button2_text, button2_text_rect)

                    color3 = button3_hover if button3_rect.collidepoint(mouse_pos) else button3_color
                    pygame.draw.rect(screen, color3, button3_rect, border_radius=10)
                    screen.blit(button3_text, button3_text_rect)

                    color4 = button4_hover if button4_rect.collidepoint(mouse_pos) else button4_color
                    pygame.draw.rect(screen, color4, button4_rect, border_radius=10)
                    screen.blit(button4_text, button4_text_rect)

                    color5 = button5_hover if button5_rect.collidepoint(mouse_pos) else button5_color
                    pygame.draw.rect(screen, color5, button5_rect, border_radius=10)
                    screen.blit(button5_text, button5_text_rect)
            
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

        pygame.quit()

asyncio.run(main())
