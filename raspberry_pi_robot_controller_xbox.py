"""Raspberry Pi 3B micro:bit grid controller."""

import asyncio
import os
import sys
from collections import deque

from bleak import BleakClient, BleakScanner

UART_TX = "6e400003-b5a3-f393-e0a9-e50e24dcca9e"

ROWS = 11
COLS = 8
FRAME_RATE = 30
MOVE_DELAY = 0.4       # Seconds between grid steps
TURN_DELAY = 5.0       # Seconds to allow the robot to complete a turn

GRID = [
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

# All targets and the starting position must be open cells (0).
START = (0, 1)
TARGETS = [
    (6, 7, "Go to (6, 7)", (50, 160, 70)),
    (2, 7, "Go to (2, 7)", (50, 100, 190)),
    (5, 2, "Go to (5, 2)", (140, 80, 170)),
]


def open_display(pygame):
    """Use the same fullscreen display approach as the working Pi script."""
    if sys.platform.startswith("linux") and not (
        os.getenv("DISPLAY") or os.getenv("WAYLAND_DISPLAY")
    ):
        os.environ.setdefault("SDL_VIDEODRIVER", "kmsdrm")

    pygame.display.init()
    pygame.font.init()

    flags = pygame.FULLSCREEN
    if pygame.display.get_driver().lower() == "kmsdrm":
        os.environ.setdefault("SDL_RENDER_DRIVER", "opengles2")
        flags |= pygame.SCALED

    sizes = pygame.display.get_desktop_sizes()
    screen_size = sizes[0] if sizes else (800, 480)
    screen = pygame.display.set_mode(screen_size, flags)
    pygame.display.set_caption("Robot")
    return screen


def find_path(grid, start, target):
    """Breadth-first search through open grid cells."""
    queue = deque([start])
    came_from = {start: None}

    while queue:
        current = queue.popleft()
        if current == target:
            break

        row, col = current
        for dr, dc in [(-1, 0), (1, 0), (0, -1), (0, 1)]:
            nr, nc = row + dr, col + dc
            if not (0 <= nr < ROWS and 0 <= nc < COLS):
                continue
            if grid[nr][nc] == 1:
                continue

            nxt = (nr, nc)
            if nxt not in came_from:
                came_from[nxt] = current
                queue.append(nxt)

    if target not in came_from:
        return []

    result = []
    current = target
    while current is not None:
        result.append(current)
        current = came_from[current]
    result.reverse()
    return result


def direction_between(old_pos, new_pos):
    old_row, old_col = old_pos
    new_row, new_col = new_pos
    if new_row < old_row:
        return "up"
    if new_row > old_row:
        return "down"
    if new_col < old_col:
        return "left"
    return "right"


def turn_command(old_direction, new_direction):
    right_turns = {
        ("up", "right"), ("right", "down"),
        ("down", "left"), ("left", "up"),
    }
    left_turns = {
        ("up", "left"), ("left", "down"),
        ("down", "right"), ("right", "up"),
    }

    if (old_direction, new_direction) in right_turns:
        return "d"
    if (old_direction, new_direction) in left_turns:
        return "a"
    # Keep the original script's command for a reverse/initial turn.
    return "s"


async def run_controller(client):
    import pygame

    pygame.init()

    # Xbox controller support.
    pygame.joystick.init()
    joysticks = [
        pygame.joystick.Joystick(i)
        for i in range(pygame.joystick.get_count())
    ]
    for joystick in joysticks:
        joystick.init()
        print("Controller connected:", joystick.get_name())
    if not joysticks:
        print("No game controller detected. You can still use the touchscreen/mouse.")

    screen = open_display(pygame)
    screen_w, screen_h = screen.get_size()

    # Fit the 8x11 grid and a button panel on small Pi displays.
    panel_w = min(230, max(170, screen_w // 3))
    cell = min(60, (screen_h - 24) // ROWS, (screen_w - panel_w - 30) // COLS)
    cell = max(18, cell)
    grid_w = COLS * cell
    grid_h = ROWS * cell
    button_h = min(54, max(38, (screen_h - 50) // 4))
    panel_gap = 12
    ui_w = grid_w + panel_w + 20
    ui_h = max(grid_h, 3 * button_h + 2 * panel_gap)
    origin_x = max(0, (screen_w - ui_w) // 2)
    origin_y = max(0, (screen_h - ui_h) // 2)
    grid_x = origin_x
    grid_y = origin_y
    panel_x = grid_x + grid_w + 20

    buttons = []
    for index, (row, col, label, color) in enumerate(TARGETS):
        rect = pygame.Rect(
            panel_x + 5,
            origin_y + index * (button_h + panel_gap),
            panel_w - 10,
            button_h,
        )
        buttons.append({
            "target": (row, col),
            "label": label,
            "color": color,
            "rect": rect,
        })

    font_size = max(18, min(30, button_h // 2))
    font = pygame.font.Font(None, font_size)
    small_font = pygame.font.Font(None, max(18, font_size - 3))
    clock = pygame.time.Clock()

    robot_row, robot_col = START
    robot_direction = "idle"
    target = None
    path = []
    moving = False
    pending_step = None
    turn_deadline = None
    last_move_time = 0.0
    last_sent_command = None
    running = True

    # The left stick moves the selection between the destination buttons.
    # On a standard Xbox layout, Y is Pygame joystick button 3.
    selected_button = 0
    stick_deadzone = 0.65
    stick_repeat_delay = 0.25
    next_stick_move = 0.0
    stick_was_neutral = True

    async def activate_button(button):
        nonlocal target, path, moving, pending_step, turn_deadline, last_move_time
        new_target = button["target"]
        new_path = find_path(GRID, (robot_row, robot_col), new_target)
        if new_path:
            await send_command("stop")
            target = new_target
            path = new_path
            moving = True
            pending_step = None
            turn_deadline = None
            last_move_time = asyncio.get_running_loop().time()
            print("New target:", target)
        else:
            print("No path to target:", new_target)

    async def send_command(command):
        nonlocal last_sent_command
        if command == last_sent_command:
            return
        await client.write_gatt_char(
            UART_TX, (command + "#").encode("utf-8"), response=False
        )
        last_sent_command = command
        print("Sent:", command)

    print("Controller ready. Click a destination button.")
    print("Press ESC to quit.")

    try:
        while running:
            now = asyncio.get_running_loop().time()

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    for index, button in enumerate(buttons):
                        if button["rect"].collidepoint(event.pos):
                            selected_button = index
                            await activate_button(button)
                            break
                elif event.type == pygame.JOYBUTTONDOWN and event.button == 3:
                    # Xbox Y button: activate the currently selected destination.
                    if buttons:
                        await activate_button(buttons[selected_button])

            # Read the left stick. Up/down selects the previous/next destination.
            if joysticks:
                joystick = joysticks[0]
                stick_y = joystick.get_axis(1)
                if abs(stick_y) < 0.30:
                    stick_was_neutral = True
                elif abs(stick_y) >= stick_deadzone and (
                    stick_was_neutral or now >= next_stick_move
                ):
                    if stick_y < 0:
                        selected_button = (selected_button - 1) % len(buttons)
                    else:
                        selected_button = (selected_button + 1) % len(buttons)
                    next_stick_move = now + stick_repeat_delay
                    stick_was_neutral = False
                    print("Selected:", buttons[selected_button]["label"])

            if moving:
                # A turn is in progress. Keep the interface responsive while
                # waiting, then move one grid cell forward.
                if pending_step is not None:
                    if now >= turn_deadline:
                        await send_command("w")
                        robot_row, robot_col = pending_step
                        if path and path[0] == pending_step:
                            path.pop(0)
                        pending_step = None
                        turn_deadline = None
                        last_move_time = now

                        if not path:
                            moving = False
                            await send_command("stop")
                            print("DESTINATION REACHED!")
                elif now - last_move_time >= MOVE_DELAY:
                    if path and path[0] == (robot_row, robot_col):
                        path.pop(0)

                    if not path:
                        moving = False
                        await send_command("stop")
                        print("DESTINATION REACHED!")
                    else:
                        next_cell = path[0]
                        new_direction = direction_between(
                            (robot_row, robot_col), next_cell
                        )

                        if new_direction != robot_direction:
                            command = turn_command(robot_direction, new_direction)
                            await send_command(command)
                            print(
                                "Direction changed:",
                                robot_direction, "->", new_direction,
                                "| command:", command,
                            )
                            robot_direction = new_direction
                            pending_step = next_cell
                            turn_deadline = now + TURN_DELAY
                        else:
                            await send_command("w")
                            robot_row, robot_col = next_cell
                            path.pop(0)
                            last_move_time = now

                            if not path:
                                moving = False
                                await send_command("stop")
                                print("DESTINATION REACHED!")

            # Draw the interface.
            screen.fill((245, 245, 245))

            for row in range(ROWS):
                for col in range(COLS):
                    x = grid_x + col * cell
                    y = grid_y + row * cell
                    rect = pygame.Rect(x, y, cell, cell)
                    if GRID[row][col] == 1:
                        pygame.draw.rect(screen, (35, 35, 35), rect)
                    pygame.draw.rect(screen, (130, 130, 130), rect, 1)

            if target is not None:
                tr, tc = target
                pygame.draw.rect(
                    screen, (40, 100, 230),
                    (grid_x + tc * cell + 5, grid_y + tr * cell + 5,
                     cell - 10, cell - 10),
                )

            if path:
                for row, col in path:
                    if (row, col) == (robot_row, robot_col):
                        continue
                    pygame.draw.circle(
                        screen, (240, 190, 20),
                        (grid_x + col * cell + cell // 2,
                         grid_y + row * cell + cell // 2),
                        max(4, cell // 7),
                    )

            pygame.draw.rect(
                screen, (220, 45, 45),
                (grid_x + robot_col * cell + 4,
                 grid_y + robot_row * cell + 4,
                 cell - 8, cell - 8),
            )

            pygame.draw.rect(
                screen, (220, 220, 220),
                (panel_x, origin_y, panel_w, ui_h),
            )

            for index, button in enumerate(buttons):
                pygame.draw.rect(
                    screen, button["color"], button["rect"], border_radius=6
                )
                if index == selected_button:
                    pygame.draw.rect(
                        screen, (255, 220, 40), button["rect"], 4, border_radius=6
                    )
                label = font.render(button["label"], True, (255, 255, 255))
                screen.blit(label, label.get_rect(center=button["rect"].center))

            status = "Moving" if moving else "Stopped"
            status_surface = small_font.render(status, True, (20, 20, 20))
            screen.blit(
                status_surface,
                (panel_x + 8, origin_y + 3 * (button_h + panel_gap) + 8),
            )

            pygame.display.flip()
            clock.tick(FRAME_RATE)
            await asyncio.sleep(1 / FRAME_RATE)

    finally:
        try:
            await send_command("stop")
        except Exception as error:
            print("Could not send stop command:", error)
        pygame.quit()


async def main():
    print("Searching for micro:bit...")
    device = await BleakScanner.find_device_by_filter(
        lambda d, adv: "micro" in (d.name or "").lower(),
        timeout=20,
    )

    if device is None:
        print("Micro:bit not found!")
        return

    print("Found:", device.name or device.address)

    async with BleakClient(device) as client:
        print("Connected!")

        # Check that the UART characteristic exists before starting Pygame.
        characteristic_found = any(
            char.uuid.lower() == UART_TX.lower()
            for service in client.services
            for char in service.characteristics
        )
        if not characteristic_found:
            print("Micro:bit UART characteristic was not found.")
            return

        await run_controller(client)


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("\nController stopped.")
