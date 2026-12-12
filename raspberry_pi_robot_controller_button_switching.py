
import asyncio
from bleak import BleakScanner, BleakClient
import time
import os
import sys

UART_RX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"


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

        import pygame
        from collections import deque

        # Raspberry Pi display setup (same driver selection as the working script).
        if sys.platform.startswith("linux") and not (
            os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")
        ):
            os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

        pygame.init()
        pygame.display.init()
        pygame.font.init()

        # Xbox controller: selection only, no direct robot movement.
        pygame.joystick.init()
        joysticks = []
        for joystick_index in range(pygame.joystick.get_count()):
            joystick = pygame.joystick.Joystick(joystick_index)
            joystick.init()
            joysticks.append(joystick)
            print("Controller connected:", joystick.get_name())
        if not joysticks:
            print("No Xbox controller detected. Mouse/touchscreen still works.")

        # --------------------------------
        # Settings
        # --------------------------------

        CELL_SIZE = 60

        ROWS = 11
        COLS = 8

        GRID_WIDTH = COLS * CELL_SIZE
        GRID_HEIGHT = ROWS * CELL_SIZE

        BUTTON_WIDTH = 250
        BUTTON_HEIGHT = 50

        WIDTH = GRID_WIDTH
        HEIGHT = GRID_HEIGHT + BUTTON_HEIGHT + 20

        robot_direction = "idle"

        # Use the Pi's display in fullscreen mode. SCALED keeps the
        # original 480x730 drawing coordinates while fitting the screen.
        display_flags = pygame.FULLSCREEN | pygame.SCALED
        if pygame.display.get_driver().lower() == "kmsdrm":
            os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")

        screen = pygame.display.set_mode((WIDTH, HEIGHT), display_flags)
        pygame.display.set_caption("Robot")

        clock = pygame.time.Clock()


        # --------------------------------
        # Grid
        # 0 = empty
        # 1 = wall
        # --------------------------------

        grid = [
            [0, 0, 0, 0, 0, 0, 1, 1],
            [1, 1, 0, 1, 1, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 1, 0, 1, 1, 0, 1, 1],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 1, 0, 1, 1, 0, 1, 1],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 1, 0, 1, 1, 0, 1, 1],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 1, 0, 1, 1, 0, 1, 1],
            [0, 0, 0, 0, 0, 0, 0, 0],
        ]


        # --------------------------------
        # Robot
        # --------------------------------

        robot_row = 1
        robot_col = 1


        # --------------------------------
        # Target (Default)
        # --------------------------------

        target_row = -1
        target_col = -1


        # --------------------------------
        # Movement
        # --------------------------------

        moving = False

        # Time between each robot movement
        MOVE_DELAY = 400  # milliseconds

        last_move_time = 0

        # The path the robot will follow
        path = []


        # --------------------------------
        # Buttons & Targets
        # --------------------------------

        button_width = BUTTON_WIDTH - 50
        button_height = 50

        buttons_data = [
            {
                "target_row": 6,
                "target_col": 7,
                "rect": pygame.Rect(WIDTH / 2 - button_width / 2 + BUTTON_WIDTH - 40, GRID_HEIGHT + 10, button_width, button_height),
                "color": "green",
                "label": "Go to (6, 7)"
            },
            {
                "target_row": 2,
                "target_col": 7,
                "rect": pygame.Rect(WIDTH / 2 - button_width / 2 -BUTTON_WIDTH + 40, GRID_HEIGHT + 10, button_width, button_height),
                "color": "blue",
                "label": "Go to (0, 8)"
            },
            {
                "target_row": 5,
                "target_col": 1,
                "rect": pygame.Rect(WIDTH / 2 - button_width / 2, GRID_HEIGHT + 10, button_width, button_height),
                "color": "purple",
                "label": "Go to (5, 0)"
            }
        ]

        # Left stick switches the selected destination; Y activates it.
        selected_button = 0
        STICK_DEADZONE = 0.65
        stick_was_deflected = False

        font = pygame.font.Font(None, 30)


        # --------------------------------
        # Find path using BFS
        # --------------------------------

        def find_path(start, target):

            queue = deque()
            queue.append(start)

            came_from = {
                start: None
            }

            while queue:

                current = queue.popleft()

                if current == target:
                    break

                row, col = current

                directions = [
                    (-1, 0),  # Up
                    (1, 0),   # Down
                    (0, -1),  # Left
                    (0, 1)    # Right
                ]

                for dr, dc in directions:

                    new_row = row + dr
                    new_col = col + dc

                    if not (
                        0 <= new_row < ROWS
                        and 0 <= new_col < COLS
                    ):
                        continue

                    if grid[new_row][new_col] == 1:
                        continue

                    new_position = (new_row, new_col)

                    if new_position in came_from:
                        continue

                    came_from[new_position] = current
                    queue.append(new_position)

            if target not in came_from:
                return []

            path = []
            current = target

            while current is not None:
                path.append(current)
                current = came_from[current]

            path.reverse()

            return path


        # --------------------------------
        # Game loop
        # --------------------------------

        running = True
        message = "stop"
        message2 = "fisk"

        while running:

            # --------------------------------
            # Events
            # --------------------------------

            for event in pygame.event.get():

                if event.type == pygame.QUIT:
                    running = False

                # --------------------------------
                # Mouse click
                # --------------------------------

                if event.type == pygame.MOUSEBUTTONDOWN:

                    for btn in buttons_data:
                        if btn["rect"].collidepoint(event.pos):

                            # Update target location based on clicked button
                            target_row = btn["target_row"]
                            target_col = btn["target_col"]

                            # Find a path from robot to the new target
                            path = find_path(
                                (robot_row, robot_col),
                                (target_row, target_col)
                            )

                            if path:
                                moving = True
                                last_move_time = pygame.time.get_ticks()
                            else:
                                print("No path to target!")
                            
                            break


            # --------------------------------
            # Robot movement
            # --------------------------------

            current_time = pygame.time.get_ticks()

            if moving:

                if current_time - last_move_time >= MOVE_DELAY:

                    if path and path[0] == (robot_row, robot_col):
                        path.pop(0)

                    if path:

                        old_row = robot_row
                        old_col = robot_col

                        if robot_row == target_row and robot_col == target_col:
                            moving = False
                            path = []
                            message = "stop"
                            print("DESTINATION REACHED!")

                        new_row, new_col = path[0]

                                                
                        # Determine new direction
                        if new_row < old_row:
                            new_direction = "up"
                        elif new_row > old_row:
                            new_direction = "down"
                        elif new_col < old_col:
                            new_direction = "left"
                        elif new_col > old_col:
                            new_direction = "right"

                        # Check if direction changed
                        if new_direction != robot_direction:

                            old_direction = robot_direction

                            # Generate turning message
                            if (old_direction, new_direction) in [
                                ("up", "right"),
                                ("right", "down"),
                                ("down", "left"),
                                ("left", "up")
                            ]:
                                message = "d"

                            elif (old_direction, new_direction) in [
                                ("up", "left"),
                                ("left", "down"),
                                ("down", "right"),
                                ("right", "up")
                            ]:
                                message = "a"

                            else:
                                message = "s"

                            print(f"Direction changed: {old_direction} -> {new_direction}")
                            print(f"Generated message: {message}")

                            robot_direction = new_direction

                        else:
                            message = "w"


                        robot_row = new_row
                        robot_col = new_col
                    else:
                        moving = False
                        message = "stop"

                    last_move_time = current_time


            # --------------------------------
            # Draw everything
            # --------------------------------

            screen.fill("white")


            # --------------------------------
            # Draw grid
            # --------------------------------

            for row in range(ROWS):

                for col in range(COLS):

                    x = col * CELL_SIZE
                    y = row * CELL_SIZE

                    if grid[row][col] == 1:
                        pygame.draw.rect(
                            screen,
                            "black",
                            (x, y, CELL_SIZE, CELL_SIZE)
                        )

                    pygame.draw.rect(
                        screen,
                        "gray",
                        (x, y, CELL_SIZE, CELL_SIZE),
                        1
                    )


            # --------------------------------
            # Draw target
            # --------------------------------

            pygame.draw.rect(
                screen,
                "blue",
                (
                    target_col * CELL_SIZE + 10,
                    target_row * CELL_SIZE + 10,
                    CELL_SIZE - 20,
                    CELL_SIZE - 20
                )
            )


            # --------------------------------
            # Draw robot
            # --------------------------------

            pygame.draw.rect(
                screen,
                "red",
                (
                    robot_col * CELL_SIZE + 5,
                    robot_row * CELL_SIZE + 5,
                    CELL_SIZE - 10,
                    CELL_SIZE - 10
                )
            )


            # --------------------------------
            # Draw side panel background
            # --------------------------------

            pygame.draw.rect(
                screen,
                "lightgray",
                (
                    GRID_WIDTH,
                    0,
                    BUTTON_WIDTH,
                    HEIGHT
                )
            )


            # --------------------------------
            # Draw all buttons
            # --------------------------------

            for btn in buttons_data:
                pygame.draw.rect(screen, btn["color"], btn["rect"])

                text = font.render(btn["label"], True, "white")
                text_rect = text.get_rect(center=btn["rect"].center)
                screen.blit(text, text_rect)

            # Yellow outline marks the selected destination button.
            pygame.draw.rect(
                screen,
                "yellow",
                buttons_data[selected_button]["rect"],
                4
            )


            # --------------------------------
            # Show path
            # --------------------------------

            if path:

                for row, col in path:

                    if row == robot_row and col == robot_col:
                        continue

                    pygame.draw.circle(
                        screen,
                        "yellow",
                        (
                            col * CELL_SIZE + CELL_SIZE // 2,
                            row * CELL_SIZE + CELL_SIZE // 2
                        ),
                        10
                    )


            # --------------------------------
            # Update display
            # --------------------------------

            pygame.display.flip()

            clock.tick(60)


            if message.upper() == "Q":
                break

            if message != "a" and message != "d" and message != "180 grader" and message != "stop":
                message = "w"

            if message != message2:
                await client.write_gatt_char(
                    UART_RX,
                    (message + "#").encode("utf-8"),
                    response=False
                )
                print("Sent:", message)
            if message == "a" or message == "d":
                time.sleep(5)
                message = "w"
                await client.write_gatt_char(
                    UART_RX,
                    (message + "#").encode("utf-8"),
                    response=False
                )
                print("Sent:", message)
            message2 = message

            if message == "w":
                time.sleep(1)

asyncio.run(main())