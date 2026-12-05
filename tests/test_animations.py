"""Offline checks for running demo frames and motion input."""
import importlib.util
from pathlib import Path
import unittest

from pomodoro_ui import render

spec = importlib.util.spec_from_file_location(
    'animations', Path(__file__).resolve().parents[1] / 'scripts/render-animations.py')
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)


class AnimationTests(unittest.TestCase):
    def test_focus_running_emission_and_pause(self):
        app = demo.make_app('focus')
        render(app, now=0)
        app.elapsed += .5
        before = render(app, now=.5)
        self.assertTrue(app._focus_stream.particles)
        self.assertLess(app.remaining(), 630)
        app.state = 'paused'
        paused = render(app, now=1)
        self.assertEqual(paused, render(app, now=10))
        self.assertEqual(len(before), 12000)

    def test_scripted_tilt_changes_real_sand(self):
        app = demo.make_app('break')
        render(app, now=0)
        before = app._sand_box.image().tobytes()
        for step in range(1, 121):
            app.elapsed = 180 + step / 60
            app.sand_gravity = demo.scripted_gravity(step / 60)
            render(app, now=step / 60)
        self.assertNotEqual(before, app._sand_box.image().tobytes())
        self.assertGreater(app.sand_gravity[0], .9)
        self.assertLess(demo.scripted_gravity(6)[0], -.9)
        self.assertEqual(app.remaining(), 118)

    def test_focus_seed_is_reproducible(self):
        a, b = demo.make_app('focus'), demo.make_app('focus')
        for step in range(30):
            a.elapsed = b.elapsed = 270 + step / 60
            self.assertEqual(render(a, now=step / 60), render(b, now=step / 60))


if __name__ == '__main__':
    unittest.main()
