import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from pomodoro_core import Pomodoro
from pomodoro_ui import render
from pomodoro_sand_fast import SandBox

class OfflineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.app = Pomodoro(Path(self.temp.name) / 'state.json')
        self.app.visible = True

    def test_pause_resume_reset(self):
        a = self.app
        with patch('pomodoro_core.time.monotonic', return_value=100):
            a.toggle()
            self.assertEqual(a.state, 'running')
            a.toggle()
            self.assertEqual(a.remaining(), a.total_seconds)
            a.toggle()
            self.assertEqual(a.state, 'running')
            a.reset_timer()
            self.assertEqual(a.state, 'ready')

    def test_completion_and_long_break(self):
        a = self.app
        a.sessions = 3
        a.state = 'running'
        a.deadline = 99
        with patch('pomodoro_core.time.monotonic', return_value=100):
            a.tick()
            self.assertEqual(a.sessions, 4)
            self.assertEqual(a.completion_countdown(100), 5)
        with patch('pomodoro_core.time.monotonic', return_value=106):
            a.tick()
            self.assertEqual((a.phase, a.state), ('long_break', 'running'))
            self.assertEqual(a.total_seconds, 900)

    def test_recovery(self):
        a = self.app
        a.state = 'paused'
        a.paused_remaining = 123
        a.save()
        b = Pomodoro(a.storage)
        self.assertTrue(b.resume_pending)
        self.assertEqual(b.remaining(), 123)

    def test_duration_bounds(self):
        for _ in range(30): self.app.adjust(-1)
        self.assertEqual(self.app.selected_minutes, 1)
        for _ in range(30): self.app.adjust(1)
        self.assertEqual(self.app.selected_minutes, 120)

    def test_frames(self):
        a = self.app
        for phase in ('focus', 'break', 'long_break'):
            a.phase = phase
            for state in ('ready', 'paused', 'complete'):
                a.state = state
                a.paused_remaining = a.total_seconds / 2
                self.assertEqual(len(render(a, now=100)), 12000)

    def test_native_sand_conservation_and_erosion(self):
        b = SandBox(.5, 0)
        b.step(.5, .1, (.7, .7))
        self.assertEqual(bytes(b.grid).count(1) + len(b.air), b.count)
        b.step(.4, .2, (0, 1))
        self.assertEqual(b.count, round(.4 * 21600))
        self.assertEqual(bytes(b.grid).count(1) + len(b.air), b.count)
        before = b.image().tobytes()
        self.assertEqual(before, b.step(.1, 1, (1, 0), paused=True).tobytes())

if __name__ == '__main__': unittest.main()
