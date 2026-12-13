<<<<<<< HEAD
"""Control a micro:bit with grid BFS pathfinding, mouse clicks, and an evdev Xbox controller."""

import asyncio
from collections import deque
import os
import sys

from bleak import BleakClient, BleakScanner

try:
    from evdev import InputDevice, ecodes
except ImportError:
    InputDevice = None
    ecodes = None


UART_RX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
GAMEPAD_PATH = "/dev/input/event5"
STICK_DEADZONE = 0.65
FRAME_RATE = 60

# Must be set before importing pygame on Raspberry Pi without X11/Wayland.
if sys.platform.startswith("linux") and not (
    os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")
):
    os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

import pygame


def open_display(width, height):
    pygame.display.init()
    pygame.font.init()

    flags = pygame.FULLSCREEN
    if pygame.display.get_driver().lower() == "kmsdrm":
        os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
        flags |= pygame.SCALED

    try:
        screen = pygame.display.set_mode((width, height), flags)
    except pygame.error as exc:
        print("Fullscreen KMSDRM mode failed, falling back to native desktop size:", exc)
        screen_size = pygame.display.get_desktop_sizes()[0]
        screen = pygame.display.set_mode(screen_size, flags)

    pygame.display.set_caption("Robot")
    print("Active driver and screen size:", pygame.display.get_driver(), screen.get_size())
    return screen


def open_gamepad():
    if InputDevice is None:
        print("Gamepad unavailable: evdev is not installed. Continuing with mouse.")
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
        print(f"Gamepad unavailable: {error}. Continuing with mouse.")
        return None, {}

    print(f"Gamepad connected: {gamepad.name} ({gamepad.path})")
    return gamepad, axis_info


def read_gamepad(gamepad, axis_info, stick, stick_was_deflected):
    """Return (switch_delta, activate_selected, emergency_stop, new_stick_deflected)."""
    switch_delta = 0
    activate_selected = False
    emergency_stop = False

    y_codes = {
        code
        for code in (
            getattr(ecodes, "BTN_NORTH", None),
            getattr(ecodes, "BTN_Y", None),
        )
        if code is not None
    }
    activate_codes = {
        code
        for code in (
            getattr(ecodes, "BTN_SOUTH", None),
            getattr(ecodes, "BTN_A", None),
            getattr(ecodes, "BTN_WEST", None),
            getattr(ecodes, "BTN_X", None),
        )
        if code is not None
    }

    try:
        for event in gamepad.read():
            if event.type == ecodes.EV_ABS and event.code in axis_info:
                info = axis_info[event.code]
                position = 2 * (event.value - info.min) / (info.max - info.min) - 1
                stick[event.code] = max(-1.0, min(1.0, position))

                if event.code == ecodes.ABS_X:
                    x = stick[ecodes.ABS_X]
                    if abs(x) >= STICK_DEADZONE:
                        if not stick_was_deflected:
                            switch_delta += 1 if x > 0 else -1
                            stick_was_deflected = True
                    else:
                        stick_was_deflected = False

            elif event.type == ecodes.EV_KEY and event.value == 1:
                if event.code in y_codes:
                    emergency_stop = True
                elif event.code in activate_codes:
                    activate_selected = True
    except BlockingIOError:
        pass

    return switch_delta, activate_selected, emergency_stop, stick_was_deflected


async def main():
    print("Searching...")

    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "micro" in (d.name or "").lower(),
        timeout=20,
    )

    if not device:
        print("Micro:bit not found!")
        return

    gamepad, axis_info = open_gamepad()
    stick = {axis: 0.0 for axis in axis_info}
    stick_was_deflected = False

    async with BleakClient(device) as client:
        print("Connected!")
        print("\nBluetooth services:")

        for service in client.services:
            print("SERVICE:", service.uuid)

            for char in service.characteristics:
                print("  CHARACTERISTIC:", char.uuid)
                print("  PROPERTIES:", char.properties)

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

        screen = open_display(WIDTH, HEIGHT)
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
                "rect": pygame.Rect(
                    WIDTH / 2 - button_width / 2 + BUTTON_WIDTH - 40,
                    GRID_HEIGHT + 10,
                    button_width,
                    button_height,
                ),
                "color": "green",
                "label": "Go to (6, 7)",
            },
            {
                "target_row": 2,
                "target_col": 7,
                "rect": pygame.Rect(
                    WIDTH / 2 - button_width / 2 - BUTTON_WIDTH + 40,
                    GRID_HEIGHT + 10,
                    button_width,
                    button_height,
                ),
                "color": "blue",
                "label": "Go to (0, 8)",
            },
            {
                "target_row": 5,
                "target_col": 1,
                "rect": pygame.Rect(
                    WIDTH / 2 - button_width / 2,
                    GRID_HEIGHT + 10,
                    button_width,
                    button_height,
                ),
                "color": "purple",
                "label": "Go to (5, 0)",
            },
        ]

        selected_button = 0
        font = pygame.font.Font(None, 30)

        # --------------------------------
        # Find path using BFS
        # --------------------------------

        def find_path(start, target):
            queue = deque()
            queue.append(start)

            came_from = {start: None}

            while queue:
                current = queue.popleft()

                if current == target:
                    break

                row, col = current

                directions = [
                    (-1, 0),  # Up
                    (1, 0),   # Down
                    (0, -1),  # Left
                    (0, 1),   # Right
                ]

                for dr, dc in directions:
                    new_row = row + dr
                    new_col = col + dc

                    if not (0 <= new_row < ROWS and 0 <= new_col < COLS):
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

            found_path = []
            current = target

            while current is not None:
                found_path.append(current)
                current = came_from[current]

            found_path.reverse()

            return found_path

        def start_target_movement(btn):
            nonlocal target_row, target_col, path, moving, last_move_time
            target_row = btn["target_row"]
            target_col = btn["target_col"]

            path = find_path(
                (robot_row, robot_col),
                (target_row, target_col),
            )

            if path:
                moving = True
                last_move_time = pygame.time.get_ticks()
            else:
                print("No path to target!")

        # --------------------------------
        # Game loop
        # --------------------------------

        running = True
        emergency_stop = False
        message = "stop"
        message2 = "fisk"

        try:
            while running:
                # --------------------------------
                # Gamepad events (evdev)
                # --------------------------------

                if gamepad is not None:
                    try:
                        (
                            switch_delta,
                            activate_selected,
                            emergency_stop,
                            stick_was_deflected,
                        ) = read_gamepad(
                            gamepad,
                            axis_info,
                            stick,
                            stick_was_deflected,
                        )
                        if emergency_stop:
                            moving = False
                            path = []
                            message = "stop"
                            running = False
                            print("EMERGENCY STOP (Y pressed) - exiting script.")
                        else:
                            if switch_delta != 0:
                                selected_button = (
                                    selected_button + switch_delta
                                ) % len(buttons_data)
                                print("Selected button:", selected_button)
                            if activate_selected:
                                start_target_movement(buttons_data[selected_button])
                    except OSError as error:
                        print(f"Gamepad disconnected: {error}")
                        gamepad.close()
                        gamepad = None

                if not running and emergency_stop:
                    try:
                        await client.write_gatt_char(
                            UART_RX,
                            b"stop#",
                            response=False,
                        )
                        print("Sent emergency: stop")
                    except Exception as exc:
                        print("Failed to send emergency stop:", exc)
                    break

                # --------------------------------
                # Pygame events
                # --------------------------------

                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False

                    if event.type == pygame.MOUSEBUTTONDOWN:
                        for idx, btn in enumerate(buttons_data):
                            if btn["rect"].collidepoint(event.pos):
                                selected_button = idx
                                start_target_movement(btn)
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
                            else:
                                new_row, new_col = path[0]

                                if new_row < old_row:
                                    new_direction = "up"
                                elif new_row > old_row:
                                    new_direction = "down"
                                elif new_col < old_col:
                                    new_direction = "left"
                                elif new_col > old_col:
                                    new_direction = "right"
                                else:
                                    new_direction = robot_direction

                                if new_direction != robot_direction:
                                    old_direction = robot_direction

                                    if (old_direction, new_direction) in [
                                        ("up", "right"),
                                        ("right", "down"),
                                        ("down", "left"),
                                        ("left", "up"),
                                    ]:
                                        message = "d"
                                    elif (old_direction, new_direction) in [
                                        ("up", "left"),
                                        ("left", "down"),
                                        ("down", "right"),
                                        ("right", "up"),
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

                for row in range(ROWS):
                    for col in range(COLS):
                        x = col * CELL_SIZE
                        y = row * CELL_SIZE

                        if grid[row][col] == 1:
                            pygame.draw.rect(
                                screen,
                                "black",
                                (x, y, CELL_SIZE, CELL_SIZE),
                            )

                        pygame.draw.rect(
                            screen,
                            "gray",
                            (x, y, CELL_SIZE, CELL_SIZE),
                            1,
                        )

                if target_row >= 0 and target_col >= 0:
                    pygame.draw.rect(
                        screen,
                        "blue",
                        (
                            target_col * CELL_SIZE + 10,
                            target_row * CELL_SIZE + 10,
                            CELL_SIZE - 20,
                            CELL_SIZE - 20,
                        ),
                    )

                pygame.draw.rect(
                    screen,
                    "red",
                    (
                        robot_col * CELL_SIZE + 5,
                        robot_row * CELL_SIZE + 5,
                        CELL_SIZE - 10,
                        CELL_SIZE - 10,
                    ),
                )

                pygame.draw.rect(
                    screen,
                    "lightgray",
                    (
                        GRID_WIDTH,
                        0,
                        BUTTON_WIDTH,
                        HEIGHT,
                    ),
                )

                for btn in buttons_data:
                    pygame.draw.rect(screen, btn["color"], btn["rect"])

                    text = font.render(btn["label"], True, "white")
                    text_rect = text.get_rect(center=btn["rect"].center)
                    screen.blit(text, text_rect)

                pygame.draw.rect(
                    screen,
                    "yellow",
                    buttons_data[selected_button]["rect"],
                    4,
                )

                if path:
                    for row, col in path:
                        if row == robot_row and col == robot_col:
                            continue

                        pygame.draw.circle(
                            screen,
                            "yellow",
                            (
                                col * CELL_SIZE + CELL_SIZE // 2,
                                row * CELL_SIZE + CELL_SIZE // 2,
                            ),
                            10,
                        )

                pygame.display.flip()

                if message.upper() == "Q":
                    break

                if (
                    message != "a"
                    and message != "d"
                    and message != "180 grader"
                    and message != "stop"
                ):
                    message = "w"

                if message != message2:
                    await client.write_gatt_char(
                        UART_RX,
                        (message + "#").encode("utf-8"),
                        response=False,
                    )
                    print("Sent:", message)
                if message == "a" or message == "d":
                    await asyncio.sleep(5)
                    message = "w"
                    await client.write_gatt_char(
                        UART_RX,
                        (message + "#").encode("utf-8"),
                        response=False,
                    )
                    print("Sent:", message)
                message2 = message

                if message == "w":
                    await asyncio.sleep(1)

                await asyncio.sleep(1 / FRAME_RATE)
                clock.tick(60)
        finally:
            if gamepad is not None:
                gamepad.close()
            pygame.quit()


if __name__ == "__main__":
=======
"""Control a micro:bit with grid BFS pathfinding, touch/mouse clicks, and a pygame joystick."""

import asyncio
from collections import deque

from bleak import BleakClient, BleakScanner
import pygame


UART_RX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"
STICK_DEADZONE = 0.65
FRAME_RATE = 60

# Standard Xbox controller button indices in pygame.joystick (may vary slightly by device/driver).
XBOX_BTN_A = 0
XBOX_BTN_X = 2
XBOX_BTN_Y = 3


def open_display(width, height):
    pygame.display.init()
    pygame.font.init()

    try:
        screen = pygame.display.set_mode((width, height))
    except pygame.error as exc:
        print("Requested display size failed, falling back to desktop size:", exc)
        screen_size = pygame.display.get_desktop_sizes()[0]
        screen = pygame.display.set_mode(screen_size)

    pygame.display.set_caption("Robot")
    print("Active driver and screen size:", pygame.display.get_driver(), screen.get_size())
    return screen


def init_joysticks():
    pygame.joystick.init()
    joysticks = []
    for idx in range(pygame.joystick.get_count()):
        js = pygame.joystick.Joystick(idx)
        js.init()
        joysticks.append(js)
        print(f"Joystick connected [{idx}]: {js.get_name()}")
    if not joysticks:
        print("No joystick detected by pygame. Continuing with touch/mouse.")
    return joysticks


async def main():
    print("Searching...")

    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "micro" in (d.name or "").lower(),
        timeout=20,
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

        screen = open_display(WIDTH, HEIGHT)
        joysticks = init_joysticks()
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
                "rect": pygame.Rect(
                    WIDTH / 2 - button_width / 2 + BUTTON_WIDTH - 40,
                    GRID_HEIGHT + 10,
                    button_width,
                    button_height,
                ),
                "color": "green",
                "label": "Go to (6, 7)",
            },
            {
                "target_row": 2,
                "target_col": 7,
                "rect": pygame.Rect(
                    WIDTH / 2 - button_width / 2 - BUTTON_WIDTH + 40,
                    GRID_HEIGHT + 10,
                    button_width,
                    button_height,
                ),
                "color": "blue",
                "label": "Go to (0, 8)",
            },
            {
                "target_row": 5,
                "target_col": 1,
                "rect": pygame.Rect(
                    WIDTH / 2 - button_width / 2,
                    GRID_HEIGHT + 10,
                    button_width,
                    button_height,
                ),
                "color": "purple",
                "label": "Go to (5, 0)",
            },
        ]

        selected_button = 0
        font = pygame.font.Font(None, 30)

        # --------------------------------
        # Find path using BFS
        # --------------------------------

        def find_path(start, target):
            queue = deque()
            queue.append(start)

            came_from = {start: None}

            while queue:
                current = queue.popleft()

                if current == target:
                    break

                row, col = current

                directions = [
                    (-1, 0),  # Up
                    (1, 0),   # Down
                    (0, -1),  # Left
                    (0, 1),   # Right
                ]

                for dr, dc in directions:
                    new_row = row + dr
                    new_col = col + dc

                    if not (0 <= new_row < ROWS and 0 <= new_col < COLS):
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

            found_path = []
            current = target

            while current is not None:
                found_path.append(current)
                current = came_from[current]

            found_path.reverse()

            return found_path

        def start_target_movement(btn):
            nonlocal target_row, target_col, path, moving, last_move_time
            target_row = btn["target_row"]
            target_col = btn["target_col"]

            path = find_path(
                (robot_row, robot_col),
                (target_row, target_col),
            )

            if path:
                moving = True
                last_move_time = pygame.time.get_ticks()
            else:
                print("No path to target!")

        # --------------------------------
        # Game loop
        # --------------------------------

        running = True
        emergency_stop = False
        stick_was_deflected = False
        message = "stop"
        message2 = "fisk"

        try:
            while running:
                # --------------------------------
                # Pygame & Joystick events
                # --------------------------------

                for event in pygame.event.get():
                    if event.type == pygame.QUIT:
                        running = False

                    elif event.type == pygame.JOYDEVICEADDED:
                        joysticks = init_joysticks()

                    elif event.type == pygame.JOYDEVICEREMOVED:
                        joysticks = init_joysticks()

                    elif event.type == pygame.JOYAXISMOTION and event.axis == 0:
                        x = event.value
                        if abs(x) >= STICK_DEADZONE:
                            if not stick_was_deflected:
                                delta = 1 if x > 0 else -1
                                selected_button = (
                                    selected_button + delta
                                ) % len(buttons_data)
                                print("Selected button:", selected_button)
                                stick_was_deflected = True
                        else:
                            stick_was_deflected = False

                    elif event.type == pygame.JOYBUTTONDOWN:
                        if event.button == XBOX_BTN_Y:
                            moving = False
                            path = []
                            message = "stop"
                            emergency_stop = True
                            running = False
                            print("EMERGENCY STOP (Y pressed) - exiting script.")
                            break
                        elif event.button in (XBOX_BTN_A, XBOX_BTN_X):
                            start_target_movement(buttons_data[selected_button])

                    elif event.type == pygame.MOUSEBUTTONDOWN:
                        for idx, btn in enumerate(buttons_data):
                            if btn["rect"].collidepoint(event.pos):
                                selected_button = idx
                                start_target_movement(btn)
                                break

                if not running and emergency_stop:
                    try:
                        await client.write_gatt_char(
                            UART_RX,
                            b"stop#",
                            response=False,
                        )
                        print("Sent emergency: stop")
                    except Exception as exc:
                        print("Failed to send emergency stop:", exc)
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
                            else:
                                new_row, new_col = path[0]

                                if new_row < old_row:
                                    new_direction = "up"
                                elif new_row > old_row:
                                    new_direction = "down"
                                elif new_col < old_col:
                                    new_direction = "left"
                                elif new_col > old_col:
                                    new_direction = "right"
                                else:
                                    new_direction = robot_direction

                                if new_direction != robot_direction:
                                    old_direction = robot_direction

                                    if (old_direction, new_direction) in [
                                        ("up", "right"),
                                        ("right", "down"),
                                        ("down", "left"),
                                        ("left", "up"),
                                    ]:
                                        message = "d"
                                    elif (old_direction, new_direction) in [
                                        ("up", "left"),
                                        ("left", "down"),
                                        ("down", "right"),
                                        ("right", "up"),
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

                for row in range(ROWS):
                    for col in range(COLS):
                        x = col * CELL_SIZE
                        y = row * CELL_SIZE

                        if grid[row][col] == 1:
                            pygame.draw.rect(
                                screen,
                                "black",
                                (x, y, CELL_SIZE, CELL_SIZE),
                            )

                        pygame.draw.rect(
                            screen,
                            "gray",
                            (x, y, CELL_SIZE, CELL_SIZE),
                            1,
                        )

                if target_row >= 0 and target_col >= 0:
                    pygame.draw.rect(
                        screen,
                        "blue",
                        (
                            target_col * CELL_SIZE + 10,
                            target_row * CELL_SIZE + 10,
                            CELL_SIZE - 20,
                            CELL_SIZE - 20,
                        ),
                    )

                pygame.draw.rect(
                    screen,
                    "red",
                    (
                        robot_col * CELL_SIZE + 5,
                        robot_row * CELL_SIZE + 5,
                        CELL_SIZE - 10,
                        CELL_SIZE - 10,
                    ),
                )

                pygame.draw.rect(
                    screen,
                    "lightgray",
                    (
                        GRID_WIDTH,
                        0,
                        BUTTON_WIDTH,
                        HEIGHT,
                    ),
                )

                for btn in buttons_data:
                    pygame.draw.rect(screen, btn["color"], btn["rect"])

                    text = font.render(btn["label"], True, "white")
                    text_rect = text.get_rect(center=btn["rect"].center)
                    screen.blit(text, text_rect)

                pygame.draw.rect(
                    screen,
                    "yellow",
                    buttons_data[selected_button]["rect"],
                    4,
                )

                if path:
                    for row, col in path:
                        if row == robot_row and col == robot_col:
                            continue

                        pygame.draw.circle(
                            screen,
                            "yellow",
                            (
                                col * CELL_SIZE + CELL_SIZE // 2,
                                row * CELL_SIZE + CELL_SIZE // 2,
                            ),
                            10,
                        )

                pygame.display.flip()

                if message.upper() == "Q":
                    break

                if (
                    message != "a"
                    and message != "d"
                    and message != "180 grader"
                    and message != "stop"
                ):
                    message = "w"

                if message != message2:
                    await client.write_gatt_char(
                        UART_RX,
                        (message + "#").encode("utf-8"),
                        response=False,
                    )
                    print("Sent:", message)
                if message == "a" or message == "d":
                    await asyncio.sleep(5)
                    message = "w"
                    await client.write_gatt_char(
                        UART_RX,
                        (message + "#").encode("utf-8"),
                        response=False,
                    )
                    print("Sent:", message)
                message2 = message

                if message == "w":
                    await asyncio.sleep(1)

                await asyncio.sleep(1 / FRAME_RATE)
                clock.tick(60)
        finally:
            pygame.quit()


if __name__ == "__main__":
>>>>>>> branch 'main' of https://github.com/dillidelllfin/dillis-creeper-map.git
    asyncio.run(main())
