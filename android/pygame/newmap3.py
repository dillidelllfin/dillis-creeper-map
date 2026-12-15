"""Android version of raspwork.py. Keep this beside controller.py in Pydroid 3."""

from collections import deque
import select

from controller import BACK, PAUSE, connect, draw, layout, load_background
import pygame


STICK_DEADZONE = 0.80
STICK_MOVE_DELTA = 0.35  # Minimum movement away from an axis's resting value
TRIGGER_DEADZONE = 0.75
MANUAL_STEP_DELAY = 200  # milliseconds between manual/bumper command refreshes
RT_STEP_DELAY = 150  # milliseconds between continuous RT tile steps
FRAME_RATE = 60

# Standard Xbox controller button/axis indices in pygame.joystick (may vary by device/driver).
XBOX_BTN_A = 0
XBOX_BTN_X = 2
XBOX_BTN_Y = 3
XBOX_BTN_LB = (4, 9)
XBOX_BTN_RB = (5, 10)
XBOX_BTN_LT = 4  # Fallback button index if LT reports as a button
XBOX_BTN_RT = 5  # Fallback button index if RT reports as a button
LEFT_STICK_X = 0
LEFT_STICK_Y = 1
RIGHT_STICK_X = 2
RIGHT_STICK_Y = 3
LT_TRIGGER_AXES = (5,)  # Avoid axis 2 so RIGHT_STICK_X = 2 does not trigger LT
RT_TRIGGER_AXES = (4,)  # Separate trigger axis for RT tile-snapping movement
ROTATE_TIME = 2090
DRIVE_TIME = 1000
MOVE_DELAY = 1000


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


def is_trigger_held(value):
    # Unpressed triggers typically rest around -1.0 (SDL) or 0.0 (Android).
    if value <= -0.5 or value <= 0.05:
        return False
    return value >= TRIGGER_DEADZONE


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
            [1, 1, 1, 0, 0, 0, 0, 0],
            [1, 1, 1, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 1, 1, 0, 0, 0, 0, 0],
            [1, 1, 1, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [0, 0, 0, 0, 0, 0, 0, 0],
            [1, 1, 1, 1, 1, 1, 0, 0],
        ]

        # --------------------------------
        # Robot & Map Display Position
        # --------------------------------

        robot_row = 1
        robot_col = 1
        map_row = robot_row
        map_col = robot_col

        # --------------------------------
        # Target (Default)
        # --------------------------------

        target_row = -1
        target_col = -1

        # --------------------------------
        # Movement
        # --------------------------------

        moving = False
        manual_override = False
        rt_snap_mode = False
        lt_held = False
        lt_axis_held = False
        lt_button_held = False
        rt_held = False
        rt_axis_held = False
        rt_button_held = False
        lb_held = False
        rb_held = False
        saved_target = None
        pending_turns = []
        active_step = None

        # Time between each robot movement  # milliseconds

        last_move_time = 0
        last_manual_step_time = 0
        last_rt_step_time = 0
        stick_axes = {
            LEFT_STICK_X: 0.0,
            LEFT_STICK_Y: 0.0,
            RIGHT_STICK_X: 0.0,
            RIGHT_STICK_Y: 0.0,
        }
        stick_rest = {}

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

        def turn_commands_for(old_dir, new_dir):
            if old_dir == "idle" or new_dir == old_dir:
                return []
            if (old_dir, new_dir) in [
                ("up", "right"),
                ("right", "down"),
                ("down", "left"),
                ("left", "up"),
            ]:
                return ["d"]
            if (old_dir, new_dir) in [
                ("up", "left"),
                ("left", "down"),
                ("down", "right"),
                ("right", "up"),
            ]:
                return ["a"]
            if (old_dir, new_dir) in [
                ("up", "down"),
                ("down", "up"),
                ("left", "right"),
                ("right", "left"),
            ]:
                # Two 90-degree rotation steps for a 180-degree reversal.
                return ["a", "a"]
            return []

        def start_target_movement(btn):
            nonlocal target_row, target_col, path, moving, last_move_time, status
            nonlocal message, turn_until, drive_until, manual_override, rt_snap_mode, saved_target
            nonlocal map_row, map_col, pending_turns, active_step
            manual_override = False
            rt_snap_mode = False
            pending_turns = []
            active_step = None
            map_row, map_col = robot_row, robot_col
            saved_target = (btn["target_row"], btn["target_col"])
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
                saved_target = None
                turn_until = drive_until = 0
                message = "stop"
                status = "No path to target!"
                print(status)

        def sync_trigger_states():
            nonlocal lt_held, rt_held, manual_override, rt_snap_mode
            nonlocal moving, path, saved_target, message, turn_until, drive_until
            nonlocal status, map_row, map_col, pending_turns, active_step

            new_lt = lt_axis_held or lt_button_held
            new_rt = rt_axis_held or rt_button_held
            if new_lt == lt_held and new_rt == rt_held:
                return

            was_active = lt_held or rt_held
            lt_held = new_lt
            rt_held = new_rt
            now_active = lt_held or rt_held

            if now_active and not was_active:
                if moving and target_row >= 0 and target_col >= 0:
                    saved_target = (target_row, target_col)
                moving = False
                path = []
                pending_turns = []
                active_step = None
                turn_until = drive_until = 0
                message = "stop"

            manual_override = lt_held and not rt_held
            rt_snap_mode = rt_held

            if rt_snap_mode:
                map_row, map_col = robot_row, robot_col
                message = "stop"
                status = "RT continuous snap (sending stop)"
                print("RT held - continuous tile snapping active (sending stop).")
            elif manual_override:
                status = "LT manual control (map frozen)"
                print("LT held - manual stick mode active (map frozen).")
            else:
                map_row, map_col = robot_row, robot_col
                message = "stop"
                if saved_target is not None and (robot_row, robot_col) != saved_target:
                    resumed_path = find_path((robot_row, robot_col), saved_target)
                    if resumed_path:
                        target_row, target_col = saved_target
                        path = resumed_path
                        moving = True
                        last_move_time = pygame.time.get_ticks()
                        status = f"Go to ({target_row}, {target_col})"
                        print("Trigger released - resuming BFS path.")
                    else:
                        saved_target = None
                        status = "Select a target"
                else:
                    saved_target = None
                    status = "Select a target"

        # --------------------------------
        # Game loop
        # --------------------------------

        stick_was_deflected = False
        message = "stop"
        message2 = None
        last_send = 0
        # Preserve the original turn and drive times without blocking
        # Android events or the companion's socket timeout.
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
                        stick_rest.clear()

                    elif event.type == pygame.JOYDEVICEREMOVED:
                        if moving:
                            return
                        joysticks = init_joysticks()
                        stick_was_deflected = False
                        stick_rest.clear()
                        lt_axis_held = False
                        lt_button_held = False
                        rt_axis_held = False
                        rt_button_held = False
                        lb_held = False
                        rb_held = False
                        stick_axes = {
                            LEFT_STICK_X: 0.0,
                            LEFT_STICK_Y: 0.0,
                            RIGHT_STICK_X: 0.0,
                            RIGHT_STICK_Y: 0.0,
                        }
                        sync_trigger_states()

                    elif event.type == pygame.JOYAXISMOTION:
                        if event.axis in stick_axes:
                            val = event.value
                            if event.axis not in stick_rest:
                                stick_rest[event.axis] = val if abs(val) > 0.5 else 0.0
                            elif abs(val - stick_rest[event.axis]) < 0.12:
                                stick_rest[event.axis] = 0.8 * stick_rest[event.axis] + 0.2 * val
                            stick_axes[event.axis] = val

                        if event.axis in LT_TRIGGER_AXES:
                            lt_axis_held = is_trigger_held(event.value)
                            sync_trigger_states()

                        if event.axis in RT_TRIGGER_AXES:
                            rt_axis_held = is_trigger_held(event.value)
                            sync_trigger_states()

                        if not (lt_held or rt_held) and event.axis == LEFT_STICK_X:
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
                        if event.button in XBOX_BTN_LB:
                            lb_held = True
                        elif event.button in XBOX_BTN_RB:
                            rb_held = True
                        elif event.button == XBOX_BTN_LT:
                            lt_button_held = True
                            sync_trigger_states()
                        elif event.button == XBOX_BTN_RT:
                            rt_button_held = True
                            sync_trigger_states()
                        elif not (lt_held or rt_held):
                            if event.button == XBOX_BTN_Y:
                                return
                            elif event.button in (XBOX_BTN_A, XBOX_BTN_X):
                                start_target_movement(buttons_data[selected_button])

                    elif event.type == pygame.JOYBUTTONUP:
                        if event.button in XBOX_BTN_LB:
                            lb_held = False
                        elif event.button in XBOX_BTN_RB:
                            rb_held = False
                        elif event.button == XBOX_BTN_LT:
                            lt_button_held = False
                            sync_trigger_states()
                        elif event.button == XBOX_BTN_RT:
                            rt_button_held = False
                            sync_trigger_states()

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

                if rt_snap_mode:
                    message = "stop"
                    best_axis = None
                    best_mag = 0.0
                    for ax, val in stick_axes.items():
                        rest = stick_rest.get(ax, 0.0)
                        moved_from_rest = abs(val - rest) >= STICK_MOVE_DELTA
                        mag = abs(val)
                        if moved_from_rest and mag >= STICK_DEADZONE and mag > best_mag:
                            best_mag = mag
                            best_axis = ax

                    if best_axis is not None:
                        val = stick_axes[best_axis]
                        next_row, next_col = robot_row, robot_col
                        if best_axis in (LEFT_STICK_Y, RIGHT_STICK_Y):
                            if val < 0:
                                desired_dir = "up"
                                next_row -= 1
                            else:
                                desired_dir = "down"
                                next_row += 1
                        else:
                            if val < 0:
                                desired_dir = "left"
                                next_col -= 1
                            else:
                                desired_dir = "right"
                                next_col += 1

                        in_bounds_and_open = (
                            0 <= next_row < ROWS
                            and 0 <= next_col < COLS
                            and grid[next_row][next_col] == 0
                        )
                        if in_bounds_and_open and current_time - last_rt_step_time >= RT_STEP_DELAY:
                            robot_direction = desired_dir
                            robot_row = next_row
                            robot_col = next_col
                            map_row = robot_row
                            map_col = robot_col
                            last_rt_step_time = current_time
                            print(f"RT continuous snap -> ({map_row}, {map_col}) [sending stop]")

                elif lb_held or rb_held:
                    moving = False
                    path = []
                    pending_turns = []
                    active_step = None
                    turn_until = drive_until = 0
                    message = "a" if lb_held else "d"
                    if current_time - last_manual_step_time >= MANUAL_STEP_DELAY:
                        last_manual_step_time = current_time
                        print(f"Bumper rotate cmd={message}")

                elif manual_override:
                    best_axis = None
                    best_mag = 0.0
                    for ax, val in stick_axes.items():
                        rest = stick_rest.get(ax, 0.0)
                        moved_from_rest = abs(val - rest) >= STICK_MOVE_DELTA
                        mag = abs(val)
                        if moved_from_rest and mag >= STICK_DEADZONE and mag > best_mag:
                            best_mag = mag
                            best_axis = ax

                    if best_axis is None:
                        message = "stop"
                    else:
                        val = stick_axes[best_axis]
                        if best_axis in (LEFT_STICK_Y, RIGHT_STICK_Y):
                            cmd = "w" if val < 0 else "s"
                        else:
                            cmd = "a" if val < 0 else "d"

                        message = cmd
                        if current_time - last_manual_step_time >= MANUAL_STEP_DELAY:
                            last_manual_step_time = current_time
                            print(f"LT manual cmd={message} (axis {best_axis}, val={val:.2f})")

                elif not moving and message in ("a", "d") and not (lb_held or rb_held):
                    message = "stop"

                if turn_until and current_time >= turn_until:
                    turn_until = 0
                    if pending_turns:
                        next_turn = pending_turns.pop(0)
                        message = next_turn
                        message2 = None
                        turn_until = current_time + ROTATE_TIME
                        print(f"Queued rotation step: {message}")
                    elif active_step is not None:
                        new_row, new_col, new_direction = active_step
                        active_step = None
                        robot_direction = new_direction
                        robot_row = new_row
                        robot_col = new_col
                        map_row = robot_row
                        map_col = robot_col
                        message = "w"
                        drive_until = current_time + DRIVE_TIME

                if moving and not turn_until and not pending_turns and active_step is None and current_time >= drive_until:
                    if current_time - last_move_time >= MOVE_DELAY:
                        if path and path[0] == (robot_row, robot_col):
                            path.pop(0)

                        if path:
                            old_row = robot_row
                            old_col = robot_col

                            if robot_row == target_row and robot_col == target_col:
                                moving = False
                                saved_target = None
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

                                turns = turn_commands_for(robot_direction, new_direction)
                                if turns:
                                    old_direction = robot_direction
                                    pending_turns = turns[1:]
                                    active_step = (new_row, new_col, new_direction)
                                    message = turns[0]
                                    turn_until = current_time + ROTATE_TIME
                                    if message == "d":
                                        turn_until = current_time + ROTATE_TIME
                                    print(f"Direction changed: {old_direction} -> {new_direction}, turns={turns}")
                                else:
                                    robot_direction = new_direction
                                    robot_row = new_row
                                    robot_col = new_col
                                    map_row = robot_row
                                    map_col = robot_col
                                    message = "w"
                                    drive_until = current_time + DRIVE_TIME
                        else:
                            moving = False
                            saved_target = None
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

                if target_row >= 0 and target_col >= 0 and not manual_override:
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
                        map_col * CELL_SIZE + 5,
                        map_row * CELL_SIZE + 5,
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

                if path and not manual_override:
                    for row, col in path:
                        if row == map_row and col == map_col:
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