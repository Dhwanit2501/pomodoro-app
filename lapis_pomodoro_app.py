#!/usr/bin/env python3
"""Persistent, button-controlled Pomodoro app for the Lapis built-in display."""

import asyncio
import logging
import math
import os
from pathlib import Path
import socket
import struct
import time

from PIL import Image, ImageDraw, ImageFont
from dbus_fast import BusType, Message, MessageType
from dbus_fast.aio import MessageBus
from lapis_sdk.hwsd import LapisClient
from pomodoro_ui import render as render_ui
from pomodoro_core import Pomodoro, maintain
from pomodoro_motion import motion_loop

SERVICE = "ai.pamir.Lapis1"
PATH = "/ai/pamir/Lapis1/AppWindowManager"
INTERFACE = "ai.pamir.Lapis1.AppWindowManager"
WIDTH, HEIGHT, STRIDE = 400, 240, 50
FRAME_BYTES, HEADER_BYTES = STRIDE * HEIGHT, 56
# Multi-tap grouping window. Every tap restarts it, so a 3-tap gesture may take
# up to two windows end to end. A shorter value makes a single press feel
# snappier, but makes deliberate 2- and 3-tap gestures easier to split apart by
# accident; a longer one costs a little latency on start/pause.
TAP_WINDOW_SECONDS = 0.75
# Physical Home/Up/Down buttons are intentionally not subscribed here. They are
# reserved for the system; Pomodoro uses fingerprint NavigationGesture signals and
# its USB rotary knob only.
# The daemon allows one window per process and exposes no way to destroy one, so
# a window that outlives its use can only be cleared by a new process. When that
# happens the app exits for a fresh process and leaves this marker so the next
# run reopens the window instead of leaving the user with a blank display.
REOPEN_MARKER = Path.home() / '.local/state/lapis-pomodoro/reopen'
# External USB rotary knob: a standard HID consumer-control device that reports
# rotation as volume keys and its push button as mute. Reading it is passive, so
# the events still reach anything else that listens.
KNOB_NEXT_KEY = 115  # KEY_VOLUMEUP   -> clockwise
KNOB_PREV_KEY = 114  # KEY_VOLUMEDOWN -> counter-clockwise
KNOB_PRESS_KEY = 113  # KEY_MUTE       -> push button
KNOB_BY_ID_PREFIX = "usb-514c_"  # vendor id, as it appears in /dev/input/by-id
KNOB_BY_ID_SUFFIX = "event-kbd"
# Clicks on the knob's button needed to close the window. The button emits an
# instantaneous click with no duration, so repeated clicks are the only way to
# express a deliberate "exit" gesture on the knob.
KNOB_EXIT_CLICKS = 4


def load_font(size: int):
    for path in (
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
    ):
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


FONTS = {size: load_font(size) for size in (17, 20, 24, 28, 36, 70, 110)}


def centered(draw, y, text, size, fill=1):
    selected = FONTS[size]
    box = draw.textbbox((0, 0), text, font=selected)
    draw.text(((WIDTH - (box[2] - box[0])) // 2, y), text, font=selected, fill=fill)


class LegacyPomodoro:
    def __init__(self):
        self.selected_minutes = 15
        self.state = "ready"  # ready, running, paused, complete
        self.deadline = 0.0
        self.paused_remaining = 0.0
        self.completed_at = None
        self.visible = False
        self.changed = True

    def remaining(self):
        if self.state == "running":
            return max(0.0, self.deadline - time.monotonic())
        if self.state == "paused":
            return self.paused_remaining
        if self.state == "complete":
            return 0.0
        return self.selected_minutes * 60.0

    def tick(self):
        if self.state == "running" and self.remaining() <= 0:
            self.state = "complete"
            self.completed_at = time.monotonic()
            self.changed = True

    def adjust(self, delta):
        # Duration is intentionally immutable once a timer has started. Reset
        # it before choosing a different duration.
        if self.state not in ("ready", "complete"):
            return
        durations = (1, 5, 10, 15, 30, 45, 60, 90, 120)
        current = min(range(len(durations)), key=lambda i: abs(durations[i] - self.selected_minutes))
        step = 1 if delta > 0 else -1 if delta < 0 else 0
        self.selected_minutes = durations[min(len(durations) - 1, max(0, current + step))]
        self.state = "ready"
        self.changed = True

    def toggle(self):
        if not self.visible:
            return
        if self.state in ("ready", "complete"):
            self.state = "running"
            self.completed_at = None
            self.deadline = time.monotonic() + self.selected_minutes * 60
        elif self.state == "running":
            self.paused_remaining = self.remaining()
            self.state = "paused"
        elif self.state == "paused":
            self.deadline = time.monotonic() + self.paused_remaining
            self.state = "running"
        self.changed = True

    def reset(self):
        if not self.visible:
            return
        self.state = "ready"
        self.paused_remaining = 0
        self.completed_at = None
        self.changed = True

    def render(self):
        return render_ui(self)

    def render_legacy(self):
        image = Image.new("1", (WIDTH, HEIGHT), 0)
        draw = ImageDraw.Draw(image)
        if self.state == "ready":
            centered(draw, 15, "POMODORO", 28)
            centered(draw, 55, f"{self.selected_minutes} MIN", 70)
            centered(draw, 145, "SWIPE UP / DOWN  +5 / -5", 17)
            draw.text((20, 177), "PRESS START", font=FONTS[17], fill=1)
            reset_label = "DOUBLE RESET"
            reset_box = draw.textbbox((0, 0), reset_label, font=FONTS[17])
            draw.text((WIDTH - 20 - (reset_box[2] - reset_box[0]), 177), reset_label, font=FONTS[17], fill=1)
        elif self.state in ("running", "paused"):
            seconds = max(0, int(self.remaining() + 0.999))
            minutes, seconds = divmod(seconds, 60)
            total = max(60, self.selected_minutes * 60)
            progress = min(1.0, max(0.0, 1.0 - self.remaining() / total))

            # The whole display is the progress indicator: elapsed time fills
            # the screen from left to right. Text switches polarity after the
            # fill crosses the midpoint and uses an outline for legibility at
            # the moving boundary.
            fill_width = int(WIDTH * progress)
            if fill_width:
                draw.rectangle((0, 0, fill_width - 1, HEIGHT - 1), fill=1)
            text_fill = 0 if progress >= 0.5 else 1
            text_stroke = 1 - text_fill
            # Status pinned to the top-right corner, away from the big timer.
            status = "PAUSED" if self.state == "paused" else "FOCUS"
            status_font = FONTS[20]
            status_box = draw.textbbox((0, 0), status, font=status_font)
            draw.text(
                (WIDTH - 20 - (status_box[2] - status_box[0]), 12),
                status,
                font=status_font,
                fill=text_fill,
                stroke_width=2,
                stroke_fill=text_stroke,
            )
            # Oversized countdown, optically centered on the display.
            # textbbox measures the inked area, so aligning the ink bounds
            # centers the digits regardless of each glyph's side bearings.
            timer_text = f"{minutes:02d}:{seconds:02d}"
            timer_font = FONTS[110]
            timer_box = draw.textbbox((0, 0), timer_text, font=timer_font)
            text_width = timer_box[2] - timer_box[0]
            draw.text(
                ((WIDTH - text_width) // 2 - timer_box[0], 55),
                timer_text,
                font=timer_font,
                fill=text_fill,
                stroke_width=3,
                stroke_fill=text_stroke,
            )
        else:
            # Flash the entire display exactly five times (five bright pulses,
            # 250 ms on and 250 ms off), then settle on the completion screen.
            elapsed = 99.0 if self.completed_at is None else time.monotonic() - self.completed_at
            if elapsed < 2.5:
                pulse = int(elapsed / 0.25)
                draw.rectangle((0, 0, WIDTH - 1, HEIGHT - 1), fill=1 if pulse % 2 == 0 else 0)
            else:
                centered(draw, 30, "POMODORO", 28)
                centered(draw, 78, "COMPLETE!", 36)
                centered(draw, 137, "PRESS SENSOR TO RESTART", 20)
                # Draw these as separate labels near opposite edges so the
                # visual gap is much wider than whitespace inside one string.
                draw.text((20, 175), "DOUBLE RESET", font=FONTS[17], fill=1)
                exit_label = "HOLD 2S EXIT"
                exit_box = draw.textbbox((0, 0), exit_label, font=FONTS[17])
                draw.text((WIDTH - 20 - (exit_box[2] - exit_box[0]), 175), exit_label, font=FONTS[17], fill=1)
        packed = image.tobytes()
        if len(packed) != FRAME_BYTES:
            raise RuntimeError(f"unexpected frame size: {len(packed)}")
        return packed


def make_frame(header, payload, sequence):
    output = bytearray(HEADER_BYTES + FRAME_BYTES)
    output[:4] = b"LPFW"
    struct.pack_into("<HHHH", output, 4, 1, 1, HEADER_BYTES, 1)
    output[12:24] = header[12:24]
    struct.pack_into("<Q", output, 24, sequence)
    output[32:40] = header[32:40]
    struct.pack_into("<QII", output, 40, 0, FRAME_BYTES, 0)
    output[HEADER_BYTES:] = payload
    return bytes(output)


async def create_window():
    client, server = socket.socketpair(
        socket.AF_UNIX, socket.SOCK_SEQPACKET | socket.SOCK_NONBLOCK | socket.SOCK_CLOEXEC
    )
    client.setsockopt(socket.SOL_SOCKET, socket.SO_SNDBUF, 16 * 1024)
    bus = await MessageBus(bus_type=BusType.SYSTEM, negotiate_unix_fd=True).connect()
    reply = await bus.call(Message(
        destination=SERVICE, path=PATH, interface=INTERFACE,
        member="CreateWindow", signature="ssh",
        body=["Pomodoro", "clock", 0], unix_fds=[server.fileno()],
    ))
    server.close()
    if reply.message_type == MessageType.ERROR:
        detail = reply.body[0] if reply.body else reply.error_name
        raise RuntimeError(f"CreateWindow failed: {reply.error_name}: {detail}")
    return bus, client


def led_pixels(app, now=None):
    """Return an 8-pixel LED frame derived from the same timer clock as UI."""
    now = time.monotonic() if now is None else now
    if app.state == "ready":
        # Dim red and blue mark the visual ends; all center LEDs remain off.
        pixels = [
            (24, 0, 0),
            (0, 0, 0),
            (0, 0, 0),
            (0, 0, 0),
            (0, 0, 0),
            (0, 0, 0),
            (0, 0, 0),
            (0, 0, 24),
        ]
        return list(reversed(pixels))
    if app.state == "running" or app.state == "paused":
        remaining = app.remaining()
        total = max(60, app.total_seconds)
        progress = min(1.0, max(0.0, 1.0 - remaining / total))
        # Breaks drain in the opposite direction, mirroring the display.
        fraction = progress if app.phase == "focus" else 1.0 - progress
        lit = fraction * 8
        pixels = []
        for index in range(8):
            level = min(1.0, max(0.0, lit - index))
            if app.phase == "focus":
                color = (int(255 * level), int(150 * level), int(25 * level))
            else:
                color = (int(25 * level), int(150 * level), int(255 * level))
            pixels.append(color)
        # A paused timer is deliberately steady; a running timer has a gentle
        # pulse on the leading LED so the hardware and display feel alive.
        if app.state == "running" and fraction < 1.0:
            pulse = 0.65 + 0.35 * (0.5 + 0.5 * math.sin(now * 3.0))
            lead = min(7, max(0, int(lit)))
            r, g, b = pixels[lead]
            pixels[lead] = (int(r * pulse), int(g * pulse), int(b * pulse))
        # The hardware's pixel order is opposite the display's visual
        # left-to-right direction, so reverse once at the boundary.
        return list(reversed(pixels))
    # Completion mirrors the display's five-flash acknowledgement.
    elapsed = 99.0 if app.completed_at is None else now - app.completed_at
    if elapsed < 2.5 and int(elapsed / 0.25) % 2 == 0:
        return [(255, 255, 255)] * 8
    return [(20, 20, 20)] * 8


async def restore_default_leds(lapis):
    """Stop Pomodoro LED output when the app is hidden or exits."""
    try:
        # Returning to the true Lapis activity-driven behavior is not exposed
        # by the public LED API. Stop is preferable to forcing a guessed preset:
        # it leaves the LEDs off until the system controller next updates them.
        await lapis.led.stop()
    except Exception:
        # LED cleanup must never kill the Pomodoro listener.
        pass


async def led_loop(app, lapis):
    """Drive LEDs only while the app window is visible."""
    app_leds_active = False
    while True:
        if app.visible:
            app_leds_active = True
            await lapis.led.set_pixels(led_pixels(app))
        elif app_leds_active:
            await restore_default_leds(lapis)
            app_leds_active = False
        await asyncio.sleep(0.05)


def find_knob_device():
    """Path to the external knob's key device, or None while it is unplugged."""
    directory = "/dev/input/by-id"
    try:
        names = sorted(os.listdir(directory))
    except OSError:
        return None
    for name in names:
        if name.startswith(KNOB_BY_ID_PREFIX) and name.endswith(KNOB_BY_ID_SUFFIX):
            path = os.path.join(directory, name)
            if os.path.exists(path):
                return path
    return None


class KnobReader:
    """Watch the external knob and report rotation and presses.

    Input events are read straight from the kernel, so the reader is integrated
    with the asyncio loop instead of blocking it. The device can be unplugged and
    reconnected at any time, so it is re-discovered as needed.
    """

    EVENT = struct.Struct("llHHi")
    EV_KEY = 1
    KEY_DOWN = 1
    RESCAN_SECONDS = 2.0

    def __init__(self, on_rotate, on_press):
        self._on_rotate = on_rotate
        self._on_press = on_press
        self._fd = None
        self._opened_path = None
        self._lost = False
        self._warned = set()

    def _needs_reopen(self):
        if self._lost:
            return True
        path = find_knob_device()
        if path is None:
            return True
        return os.path.realpath(path) != self._opened_path

    async def run(self):
        loop = asyncio.get_running_loop()
        while True:
            path = find_knob_device()
            if path is None:
                await asyncio.sleep(self.RESCAN_SECONDS)
                continue
            try:
                fd = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
            except OSError as error:
                # The usual cause is a missing device-node permission: the app
                # runs as an unprivileged user and input nodes are not readable
                # by default. Say so once per device instead of looping mutely.
                if path not in self._warned:
                    self._warned.add(path)
                    logging.warning(
                        "knob: cannot open %s (%s). If the knob is plugged in, run "
                        "ask your administrator to grant input-device access.",
                        path,
                        error,
                    )
                await asyncio.sleep(self.RESCAN_SECONDS)
                continue

            self._fd = fd
            self._opened_path = os.path.realpath(path)
            self._lost = False
            self._warned.discard(path)
            loop.add_reader(fd, self._drain)
            logging.info("knob: listening on %s", path)
            try:
                while True:
                    await asyncio.sleep(self.RESCAN_SECONDS)
                    if self._needs_reopen():
                        break
            finally:
                loop.remove_reader(fd)
                self._fd = None
                os.close(fd)
            logging.info("knob: disconnected; waiting for it to come back")

    def _drain(self):
        try:
            data = os.read(self._fd, self.EVENT.size * 64)
        except BlockingIOError:
            return
        except OSError:
            # The device went away mid-read; the watchdog reopens it.
            self._lost = True
            return
        for offset in range(0, len(data) - (len(data) % self.EVENT.size), self.EVENT.size):
            _sec, _usec, kind, code, value = self.EVENT.unpack_from(data, offset)
            # Key releases and auto-repeat would double-count rotations.
            if kind != self.EV_KEY or value != self.KEY_DOWN:
                continue
            if code == KNOB_NEXT_KEY:
                self._on_rotate(1)
            elif code == KNOB_PREV_KEY:
                self._on_rotate(-1)
            elif code == KNOB_PRESS_KEY:
                self._on_press()


async def subscribe_navigation_gesture(callback):
    """Subscribe directly to the fingerprint signal.

    The installed SDK's introspection proxy can omit NavigationGesture on this
    firmware even though the daemon exports it. A raw dbus-fast match keeps
    Pomodoro compatible with that daemon/SDK mismatch.
    """
    bus = await MessageBus(bus_type=BusType.SYSTEM).connect()
    loop = asyncio.get_running_loop()

    def handler(message):
        if (
            message.message_type is MessageType.SIGNAL
            and message.path == "/ai/pamir/Lapis1/Fingerprint"
            and message.interface == "ai.pamir.Lapis1.Fingerprint"
            and message.member == "NavigationGesture"
            and len(message.body) >= 3
        ):
            loop.call_soon(callback, message.body[0], message.body[1], message.body[2])

    # add_message_handler() alone does not install a D-Bus match rule for
    # signals. Without this rule the daemon emits the event, but this client
    # never receives it (the system panel still reacts normally).
    bus.add_message_handler(handler)
    bus._add_match_rule(
        "type='signal',sender='ai.pamir.Lapis1',"
        "path='/ai/pamir/Lapis1/Fingerprint',"
        "interface='ai.pamir.Lapis1.Fingerprint',member='NavigationGesture'"
    )
    return bus


async def serve_window(app, frame_socket):
    sequence = 1
    timing_start=time.monotonic()
    timing_frames=0
    timing_render=0.0
    timing_max=0.0
    try:
        while True:
            app.tick()
            try:
                packet = frame_socket.recv(HEADER_BYTES + FRAME_BYTES)
            except BlockingIOError:
                # Wake on socket readiness instead of adding up to 20ms of
                # polling delay to every daemon frame request.
                loop=asyncio.get_running_loop()
                ready=loop.create_future()
                def readable():
                    if not ready.done(): ready.set_result(None)
                loop.add_reader(frame_socket.fileno(),readable)
                try:
                    await ready
                finally:
                    loop.remove_reader(frame_socket.fileno())
                continue
            if not packet:
                return
            if len(packet) < HEADER_BYTES or packet[:4] != b"LPFW":
                raise RuntimeError("invalid display protocol packet")
            kind = struct.unpack_from("<H", packet, 6)[0]
            if kind == 2:  # VisibilityChanged
                app.visible = bool(struct.unpack_from("<H", packet, 10)[0] & 1)
                logging.info("visibility %s", "visible" if app.visible else "hidden")
                app.changed = True
            elif kind == 3:  # FrameRequested
                render_start=time.monotonic()
                outgoing = make_frame(packet, app.render(), sequence)
                render_ms=(time.monotonic()-render_start)*1000
                timing_frames+=1
                timing_render+=render_ms
                timing_max=max(timing_max,render_ms)
                span=time.monotonic()-timing_start
                if span>=5:
                    logging.info('display timing: %.1f fps, render mean %.1fms max %.1fms phase=%s',timing_frames/span,timing_render/timing_frames,timing_max,app.phase)
                    timing_start=time.monotonic();timing_frames=0;timing_render=0.;timing_max=0.
                while True:
                    try:
                        frame_socket.send(outgoing)
                        break
                    except BlockingIOError:
                        await asyncio.sleep(0.01)
                sequence += 1
                app.changed = False
            elif kind == 6:
                return
    finally:
        app.visible = False
        frame_socket.close()


async def main():
    # Log the effective credentials once at startup: display access is granted by
    # the lapis-display-client group, and a missing group is otherwise only
    # visible as an opaque D-Bus AccessDenied.
    logging.basicConfig(level=logging.INFO, format="%(levelname)s:%(name)s:%(message)s")
    try:
        logging.info(
            "startup: uid=%s gid=%s groups=%s",
            os.getuid(),
            os.getgid(),
            sorted(os.getgroups()),
        )
    except OSError:
        pass
    app = Pomodoro()
    maintenance_task = asyncio.create_task(maintain(app))
    activate = asyncio.Event()

    async with await LapisClient.system() as lapis:
        # Release any stale raw-pixel ownership from an earlier app instance;
        # app LEDs are opt-in and only begin after the window is visible.
        await restore_default_leds(lapis)
        led_task = asyncio.create_task(led_loop(app, lapis))
        motion_task = asyncio.create_task(motion_loop(app, lapis))
        # Fingerprint-only controls. The system GUI also observes navigation
        # gestures; after each app gesture we reselect this window so its
        # default notification/switcher action does not leave Pomodoro hidden.
        window_opened_at = 0.0
        press_count = 0
        knob_clicks = 0
        pending_press = None
        bus = None
        window_task = None

        async def close_window():
            nonlocal bus, window_task
            if window_task is not None:
                window_task.cancel()
                try:
                    await window_task
                except asyncio.CancelledError:
                    pass
                window_task = None
            if bus is not None:
                bus.disconnect()
                bus = None
            app.visible = False
            # Do not wait for the 50 ms LED loop tick: quitting the window must
            # release raw-pixel ownership immediately.
            await restore_default_leds(lapis)
            # Give the daemon a moment to retire the window before another one is
            # requested; creating a replacement too eagerly is what leaves the
            # process holding a window it cannot replace.
            await asyncio.sleep(0.4)

        async def resolve_press():
            # Each tap restarts this timer, so a run of touches is grouped:
            # 1 = start/pause, 2 = reset the timer, 3 = clear the session dots.
            # The timer and the cycle are deliberately separate: resetting the
            # clock keeps your completed sessions, so you can run several
            # sessions at different durations and clear the dots only when you
            # choose to.
            nonlocal press_count, pending_press, knob_clicks
            await asyncio.sleep(TAP_WINDOW_SECONDS)
            count = press_count
            press_count = 0
            pending_press = None
            # The gesture finished, so a later knob click starts a fresh count.
            knob_clicks = 0
            if count == 1:
                app.toggle()
            elif count == 2:
                app.reset_timer()
            elif count >= 3:
                app.reset_sessions()

        def cancel_pending_press():
            """Drop a partly-formed tap gesture without acting on it."""
            nonlocal press_count, pending_press
            press_count = 0
            if pending_press is not None:
                pending_press.cancel()
                pending_press = None

        def register_tap():
            """Feed one deliberate touch into the tap-count pipeline."""
            nonlocal press_count, pending_press
            press_count += 1
            if pending_press is not None:
                pending_press.cancel()
            pending_press = asyncio.create_task(resolve_press())

        def on_knob_rotate(steps):
            # Same meaning as a swipe: step through the duration presets. The
            # timer only accepts a new duration while it is idle and in focus, so
            # turning the knob mid-session is ignored rather than disruptive.
            if app.visible:
                app.adjust(steps)

        def on_knob_press():
            # The knob mirrors the sensor's tap for one to three presses, and a
            # fourth closes the window. Four clicks is used because the knob's
            # button reports an instantaneous click only: its down and up events
            # arrive about 3 ms apart even when the button is held down for
            # seconds, so there is no duration to measure and no way to detect a
            # hold on this hardware.
            nonlocal knob_clicks
            if not app.visible:
                activate.set()
                return
            knob_clicks += 1
            if knob_clicks >= KNOB_EXIT_CLICKS:
                # Abandon the partly-formed 1/2/3 gesture: this run is an exit.
                knob_clicks = 0
                cancel_pending_press()
                asyncio.create_task(close_window())
                return
            register_tap()

        def on_navigation_gesture(gesture, timestamp, detail):
            name = str(gesture).strip().lower().replace("_", "").replace("-", "")
            logging.info("gesture %s source=%s", name, detail)
            if name in ("up", "down", "left", "right"):
                if name == "up":
                    app.adjust(5)
                elif name == "down":
                    app.adjust(-5)
            elif name == "press":
                # A quick touch. This is the sensor's tap signal and the app's
                # main input.
                register_tap()
            elif name == "longpress":
                # Open when closed, exit when open.
                #
                # The sensor reports any sustained touch as a single LongPress
                # with no duration and no matching release event, so the app
                # cannot measure a true 2 s or 5 s hold: from the sensor's point
                # of view a 0.5 s press and a 5 s hold are the same gesture. A
                if app.visible:
                    # Guard the moment just after opening so the same touch that
                    # revealed the window cannot immediately close it.
                    if time.monotonic() - window_opened_at > 1.5:
                        asyncio.create_task(close_window())
                else:
                    activate.set()

        # The daemon exports NavigationGesture, but this SDK version can omit
        # it from its generated proxy. Subscribe through raw dbus-fast instead.
        gesture_bus = await subscribe_navigation_gesture(on_navigation_gesture)
        knob_task = asyncio.create_task(KnobReader(on_knob_rotate, on_knob_press).run())
        # A previous run cleared a stale window by restarting; honour its request
        # to bring the window straight back rather than waiting for a press.
        if REOPEN_MARKER.exists():
            try:
                REOPEN_MARKER.unlink()
            except OSError:
                logging.exception("could not clear the reopen marker")
            logging.info("reopening the window after a stale-window restart")
            activate.set()
        try:
            while True:
                await activate.wait()
                activate.clear()

                # One process may own only one app window. Close the previous
                # endpoint first, then retry while the daemon retires that
                # window or applies its creation-rate limit. Expected transient
                # errors must never terminate the long-running listener.
                await close_window()
                delay = 1
                while True:
                    try:
                        bus, frame_socket = await create_window()
                        break
                    except RuntimeError as error:
                        message = str(error)
                        if "FileExists" in message:
                            # This process still owns a window the daemon will not
                            # release. Only a new process clears that, so restart
                            # via the service manager and ask the next run to
                            # reopen the window.
                            logging.error(
                                "stale app window held by this process; restarting to clear it"
                            )
                            try:
                                REOPEN_MARKER.parent.mkdir(parents=True, exist_ok=True)
                                REOPEN_MARKER.write_text("reopen\n")
                            except OSError:
                                logging.exception("could not write the reopen marker")
                            raise SystemExit(1)
                        # Two very different causes land here: transient daemon
                        # states (window retirement, creation rate limits) and
                        # provisioning problems (the user is not in the
                        # lapis-display-client group). Neither should crash the
                        # listener, so log and retry with backoff: the app then
                        # recovers on its own once the cause is cleared.
                        if "AccessDenied" in message:
                            logging.error(
                                "App window refused (AccessDenied). Is this user in the "
                                "lapis-display-client group? Retrying in %ss.",
                                delay,
                            )
                        else:
                            logging.warning("CreateWindow failed; retrying in %ss: %s", delay, message)
                        await asyncio.sleep(delay)
                        delay = min(delay * 2, 30)
                window_opened_at = time.monotonic()
                logging.info("window created")
                window_task = asyncio.create_task(serve_window(app, frame_socket))
        finally:
            motion_task.cancel()
            try:
                await motion_task
            except asyncio.CancelledError:
                pass
            led_task.cancel()
            try:
                await led_task
            except asyncio.CancelledError:
                pass
            await restore_default_leds(lapis)
            maintenance_task.cancel()
            try:
                await maintenance_task
            except asyncio.CancelledError:
                pass
            if pending_press is not None:
                pending_press.cancel()
            knob_task.cancel()
            if window_task is not None:
                window_task.cancel()
            if bus is not None:
                bus.disconnect()
            if gesture_bus is not None:
                gesture_bus.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
