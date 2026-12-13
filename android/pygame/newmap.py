"""Android version of raspwork.py. Keep this beside controller.py in Pydroid 3."""

import select
from collections import deque

import pygame

from controller import BACK, PAUSE, connect, draw, layout, load_background


STICK_DEADZONE = 0.65
FRAME_RATE = 60

# Standard Xbox controller button indices in pygame.joystick (may vary slightly by device/driver).
XBOX_BTN_A = 0
XBOX_BTN_X = 2
XBOX_BTN_Y = 3


def tap_position(event, screen):
    if event.type == pygame.FINGERDOWN:
        return int(event.x * screen.get_width()), int(event.y * screen.get_height())
    if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1 and not getattr(event, "touch", False):
        return event.pos
    return None


def choose_connection(screen, clock):
    # Reuse the working Android controller's keypad and Dillis BLE handshake.
    image = load_background()
    view = layout(screen, image, False)
    pin = ""
    prompt = "Enter the 4-digit Dillis BLE code"
    status = prompt
    while True:
        if screen.get_size() != view[0].get_size():
            view = layout(screen, image, False)
        draw(screen, view, status, None)
        for event in pygame.event.get():
            if event.type == pygame.QUIT or (event.type == pygame.KEYDOWN and event.key in BACK):
                return None
            pos = tap_position(event, screen)
            if pos is not None:
                key = next((k for k, (rect, _) in view[1].items() if rect.collidepoint(pos)), "")
            elif event.type == pygame.KEYDOWN:
                key = getattr(event, "unicode", "")
            else:
                continue
            if key == "Demo":
                return None, "Demo"
            if key == "Clear":
                pin, status = "", prompt
            elif key.isascii() and key.isdigit():
                pin += key
                status = "Code   " + "*" * len(pin)
                if len(pin) == 4:
                    try:
                        return connect(pin), "Connected"
                    except ValueError as exc:
                        status = str(exc)
                    except OSError:
                        status = "Open Dillis BLE and connect the board first"
                    pin = ""
        clock.tick(FRAME_RATE)


def init_joysticks():
    try:
        pygame.joystick.init()
    except pygame.error as exc:
        print("Joystick unavailable:", exc)
        return []
    joysticks = []
    for idx in range(pygame.joystick.get_count()):
        js = pygame.joystick.Joystick(idx)
        js.init()
        joysticks.append(js)
        print(f"Joystick connected [{idx}]: {js.get_name()}")
    if not joysticks:
        print("No joystick detected by pygame. Continuing with touch/mouse.")
    return joysticks


def main():
    pygame.display.init()
    pygame.font.init()
    display = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    pygame.display.set_caption("Robot map")
    clock = pygame.time.Clock()
    client = None
    try:
        connection = choose_connection(display, clock)
        if connection is None:
            return
        client, mode = connection
        joysticks = init_joysticks()
        robot_direction = "idle"
        ROWS = 11
        COLS = 8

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

        # Keep the original joystick selection order and target coordinates.
        buttons_data = [
            {"target_row": 6, "target_col": 7, "color": "green"},
            {"target_row": 2, "target_col": 7, "color": "blue"},
            {"target_row": 5, "target_col": 1, "color": "purple"},
        ]
        selected_button = 0
        status = "Select a target"

        def fit_map():
            # Draw the grid in its own centered surface. Button hit tests use
            # the full display coordinates, just like the PIN keypad.
            width, height = display.get_size()
            bar = min(height // 9, width // 7)
            cell = min(width // COLS, (height - 2 * bar) // ROWS)
            board = pygame.Rect(0, 0, COLS * cell, ROWS * cell)
            board.center = width // 2, (height - 2 * bar) // 2
            gap = max(2, bar // 14)
            button_width = min(width // 3, bar * 3)
            for btn, column in zip(buttons_data, (1, -1, 0)):
                rect = pygame.Rect(0, height - 2 * bar, button_width, bar)
                rect.centerx = width // 2 + column * button_width
                btn["rect"] = rect.inflate(-2 * gap, -2 * gap)
                btn["label"] = f'Go to ({btn["target_row"]}, {btn["target_col"]})'
            stop = pygame.Rect(0, height - bar, button_width, bar)
            stop.centerx = width // 2 + button_width
            font = pygame.font.Font(None, min(bar // 2, button_width // 5))
            return display.subsurface(board), cell, font, stop.inflate(-2 * gap, -2 * gap)

        size = display.get_size()
        screen, CELL_SIZE, font, stop_rect = fit_map()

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
            nonlocal target_row, target_col, path, moving, last_move_time, status
            nonlocal message, turn_until, drive_until
            target_row = btn["target_row"]
            target_col = btn["target_col"]

            path = find_path(
                (robot_row, robot_col),
                (target_row, target_col),
            )

            if path:
                # A new target can replace the route without extending the current step.
                if not moving:
                    last_move_time = pygame.time.get_ticks()
                moving = True
                status = btn["label"]
            else:
                moving = False
                turn_until = drive_until = 0
                message = "stop"
                status = "No path to target!"
                print(status)

        # --------------------------------
        # Game loop
        # --------------------------------

        stick_was_deflected = False
        message = "stop"
        message2 = None
        last_send = 0
        # Preserve the original 5 s turn and 1 s drive times without blocking
        # Android events or the companion's 1.5 s socket timeout.
        turn_until = 0
        drive_until = 0

        try:
            while True:
                if display.get_size() != size:
                    size = display.get_size()
                    screen, CELL_SIZE, font, stop_rect = fit_map()

                # --------------------------------
                # Pygame & Joystick events
                # --------------------------------

                for event in pygame.event.get():
                    if event.type == pygame.QUIT or event.type in PAUSE:
                        return
                    elif event.type == pygame.KEYDOWN and event.key in (*BACK, pygame.K_SPACE):
                        return

                    elif event.type == pygame.JOYDEVICEADDED:
                        joysticks = init_joysticks()

                    elif event.type == pygame.JOYDEVICEREMOVED:
                        if moving:
                            return
                        joysticks = init_joysticks()
                        stick_was_deflected = False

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
                            return
                        elif event.button in (XBOX_BTN_A, XBOX_BTN_X):
                            start_target_movement(buttons_data[selected_button])

                    else:
                        pos = tap_position(event, display)
                        if pos is None:
                            continue
                        if stop_rect.collidepoint(pos):
                            return
                        for idx, btn in enumerate(buttons_data):
                            if btn["rect"].collidepoint(pos):
                                selected_button = idx
                                start_target_movement(btn)
                                break

                # --------------------------------
                # Robot movement
                # --------------------------------

                current_time = pygame.time.get_ticks()

                if turn_until and current_time >= turn_until:
                    turn_until = 0
                    message = "w"
                    drive_until = current_time + 1000

                if moving and not turn_until and current_time >= drive_until:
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
                                        # The original converts its fallback "s" to "w" before sending.
                                        message = "w"

                                    print(f"Direction changed: {old_direction} -> {new_direction}")
                                    print(f"Generated message: {message}")

                                    robot_direction = new_direction
                                else:
                                    message = "w"

                                if message in ("a", "d"):
                                    turn_until = current_time + 5000
                                else:
                                    drive_until = current_time + 1000

                                robot_row = new_row
                                robot_col = new_col
                        else:
                            moving = False
                            message = "stop"

                        if not moving:
                            status = "Destination reached"
                        last_move_time = current_time

                # --------------------------------
                # Draw everything
                # --------------------------------

                display.fill("lightgray")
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

                for btn in buttons_data:
                    pygame.draw.rect(display, btn["color"], btn["rect"])
                    text = font.render(btn["label"], True, "black" if btn["color"] == "green" else "white")
                    display.blit(text, text.get_rect(center=btn["rect"].center))

                pygame.draw.rect(display, "yellow", buttons_data[selected_button]["rect"], 4)
                pygame.draw.rect(display, "red", stop_rect)
                text = font.render("STOP / Exit", True, "white")
                display.blit(text, text.get_rect(center=stop_rect.center))
                text = font.render(f"{mode} - {status}", True, "black")
                if text.get_width() > stop_rect.left - 24:
                    width = stop_rect.left - 24
                    text = pygame.transform.smoothscale(text, (width, text.get_height() * width // text.get_width()))
                display.blit(text, text.get_rect(midright=(stop_rect.left - 12, stop_rect.centery)))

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

                if client is not None:
                    if select.select([client], [], [], 0)[0]:
                        raise ConnectionError("Dillis BLE disconnected")
                    if message != message2 or current_time - last_send >= 350:
                        # Only changed commands reach the board. The dot is local.
                        packet = message + "#" if message != message2 else ".#"
                        client.sendall(packet.encode("ascii"))
                        last_send = current_time
                if message != message2:
                    print(mode, message)
                    message2 = message

                clock.tick(FRAME_RATE)
        except OSError as exc:
            print("Connection lost. Check the robot and restart Dillis BLE:", exc)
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
