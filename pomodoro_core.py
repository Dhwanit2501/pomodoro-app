"""Persistent Pomodoro state and live-reloadable presentation."""
import asyncio
import json
import logging
import math
import os
from pathlib import Path
import re
import time
import types

ROOT = Path(__file__).resolve().parent
FOCUS_DURATIONS = (1, 5, 10, 15, 30, 45, 60, 90, 120)
# How long the completion screen stays up before the next phase starts on its
# own. Long enough to register the acknowledgement, short enough that the cycle
# never stalls waiting for input.
AUTO_START_DELAY_SECONDS = 5.0


class Pomodoro:
    def __init__(self, storage=None):
        self.storage = Path(storage) if storage else Path.home() / '.local/state/lapis-pomodoro/state.json'
        self.settings_path = ROOT / 'pomodoro-settings.json'
        self.selected_minutes = 25
        self.phase = 'focus'
        self.sessions = 0
        self.state = 'ready'
        self.deadline = 0.0
        self.paused_remaining = 0.0
        self.completed_at = None
        self.visible = False
        self.changed = True
        self.resume_pending = False
        self.chime_pending = False
        self.settings = {'chime': True, 'breathing_cue': True, 'auto_start_breaks': True}
        self._renderer = None
        self._ui_stamp = None
        self._last_save = 0
        try:
            data = json.loads(self.storage.read_text())
            saved_minutes = int(data['minutes'])
            self.selected_minutes = min(
                FOCUS_DURATIONS, key=lambda minutes: abs(minutes - saved_minutes)
            )
            self.sessions = max(0, int(data['sessions']))
            self.phase = data['phase'] if data['phase'] in ('focus', 'break', 'long_break') else 'focus'
            previous = data['state']
            if previous in ('running', 'paused'):
                self.paused_remaining = max(0, min(self.total_seconds, float(data['remaining'])))
                if previous == 'running':
                    self.paused_remaining = max(0, self.paused_remaining - max(0, time.time() - data['saved_at']))
                self.state = 'paused'
                self.resume_pending = True
            elif previous == 'complete':
                self.state = 'complete'
        except (OSError, ValueError, KeyError, TypeError):
            pass
        # Keep a fresh install on a useful standard focus duration and ensure
        # older saved values (such as 25) map to the nearest new preset.
        if self.selected_minutes not in FOCUS_DURATIONS:
            self.selected_minutes = 15
        self.reload_settings()

    @property
    def total_seconds(self):
        return (self.selected_minutes if self.phase == 'focus' else 15 if self.phase == 'long_break' else 5) * 60

    def remaining(self):
        if self.state == 'running':
            return max(0, self.deadline - time.monotonic())
        if self.state == 'paused':
            return self.paused_remaining
        return 0 if self.state == 'complete' else self.total_seconds

    def save(self):
        try:
            self.storage.parent.mkdir(parents=True, exist_ok=True)
            data = dict(minutes=self.selected_minutes, sessions=self.sessions, phase=self.phase,
                        state=self.state, remaining=self.remaining(), saved_at=time.time())
            temp = self.storage.with_suffix('.tmp')
            temp.write_text(json.dumps(data))
            temp.replace(self.storage)
            self._last_save = time.monotonic()
        except OSError:
            logging.exception('Could not save Pomodoro state')

    def reload_settings(self):
        try:
            data = json.loads(self.settings_path.read_text())
            for key in self.settings:
                if isinstance(data.get(key), bool):
                    self.settings[key] = data[key]
        except (OSError, ValueError):
            pass

    def tick(self):
        now = time.monotonic()
        if self.state == 'running' and self.remaining() <= 0:
            self.state = 'complete'
            self.completed_at = now
            if self.phase == 'focus':
                self.sessions += 1
            self.chime_pending = True
            self.save()
        elif (self.auto_starting()
              and self.completed_at is not None
              and now - self.completed_at >= AUTO_START_DELAY_SECONDS):
            # Roll straight into the break so it never waits on the user
            # reaching for the sensor.
            self.advance()
        if now - self._last_save > 5:
            self.save()
            self.reload_settings()

    def auto_starting(self):
        """True when the finished phase hands over to a break on its own.

        Only focus-to-break is automatic. Starting the next focus session is a
        deliberate act, so a finished break leaves the completion screen up
        until the user presses.
        """
        return (self.state == 'complete'
                and self.phase == 'focus'
                and self.settings.get('auto_start_breaks', True))

    def completion_countdown(self, now=None):
        """Seconds until the next phase auto-starts, or None if it will not."""
        if not self.auto_starting() or self.completed_at is None:
            return None
        now = time.monotonic() if now is None else now
        return max(0, math.ceil(AUTO_START_DELAY_SECONDS - (now - self.completed_at)))

    def advance(self):
        """Start the next phase now, leaving the completion screen."""
        if self.state == 'complete':
            if self.phase == 'focus':
                self.phase = 'long_break' if self.sessions and self.sessions % 4 == 0 else 'break'
            else:
                self.phase = 'focus'
        self.state = 'running'
        self.completed_at = None
        self.resume_pending = False
        self.deadline = time.monotonic() + self.total_seconds
        self.save()

    def adjust(self, delta):
        # System panel can obscure us during a swipe; move through the fixed
        # focus-duration presets instead of changing by arbitrary minutes.
        if self.state == 'ready' and self.phase == 'focus':
            current = min(
                range(len(FOCUS_DURATIONS)),
                key=lambda index: abs(FOCUS_DURATIONS[index] - self.selected_minutes),
            )
            step = 1 if delta > 0 else -1 if delta < 0 else 0
            next_index = min(len(FOCUS_DURATIONS) - 1, max(0, current + step))
            self.selected_minutes = FOCUS_DURATIONS[next_index]
            self.save()

    def toggle(self):
        if not self.visible:
            return
        if self.state == 'running':
            self.paused_remaining = self.remaining()
            self.state = 'paused'
        elif self.state == 'paused':
            self.resume_pending = False
            self.deadline = time.monotonic() + self.paused_remaining
            self.state = 'running'
        else:
            self.advance()
            return
        self.save()

    def reset_timer(self):
        """Return to an adjustable timer without touching the session cycle.

        Keeping the completed-session count means you can run several focus
        sessions at different durations and clear the dots only deliberately
        (see reset_sessions).
        """
        if self.visible:
            self.state = 'ready'
            self.phase = 'focus'
            self.resume_pending = False
            self.completed_at = None
            self.paused_remaining = 0
            self.save()

    def reset_sessions(self):
        """Clear the four-session cycle, leaving the timer itself untouched."""
        if self.visible:
            self.sessions = 0
            self.save()

    def reset(self):
        # Full reset, kept for any caller that wants both at once; the press
        # handling deliberately uses reset_timer()/reset_sessions() separately.
        self.reset_timer()
        self.reset_sessions()

    def render(self):
        # Execute a fresh module only after a successful compile and trial
        # render. Broken or partially saved UI edits keep the last good UI.
        path = ROOT / 'pomodoro_ui.py'
        try:
            stamp = path.stat().st_mtime_ns
            if stamp != self._ui_stamp:
                module = types.ModuleType('live_pomodoro_ui')
                exec(compile(path.read_text(), str(path), 'exec'), module.__dict__)
                trial = module.render(self)
                if len(trial) != 12000:
                    raise ValueError('Invalid frame size')
                self._renderer = module.render
                self._ui_stamp = stamp
            return self._renderer(self)
        except Exception:
            logging.exception('UI reload/render failed; retaining previous renderer')
            return self._renderer(self) if self._renderer else bytes(12000)


async def play_chime():
    try:
        process = await asyncio.create_subprocess_exec('aplay', '-l', stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        out, _ = await asyncio.wait_for(process.communicate(), 3)
        match = re.search(r'^card (\d+):.*(?:D6ch|Denali)', out.decode(), re.M)
        if not match:
            raise RuntimeError('Denali speaker not found')
        process = await asyncio.create_subprocess_exec('aplay', '-q', '-D', f'plughw:{match[1]}', str(ROOT / 'pomodoro-chime.wav'))
        try:
            await asyncio.wait_for(process.wait(), 5)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
    except Exception:
        logging.exception('Completion sound unavailable; visual completion remains active')


async def maintain(app):
    try:
        while True:
            app.tick()
            if app.chime_pending:
                app.chime_pending = False
                if app.settings['chime']:
                    await play_chime()
            await asyncio.sleep(.1)
    finally:
        app.save()
