"""Offline guide contract; render-tilt-guide.py also checks actual final piles."""
import importlib.util
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location(
    'tilt_guide', Path(__file__).resolve().parents[1]/'scripts/render-tilt-guide.py')
guide = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guide)


class TiltGuideTests(unittest.TestCase):
    def test_screen_coordinate_directions(self):
        for t, expected in [(1,(0,1)), (5,(-1,0)), (9,(1,0)),
                            (13,(0,1)), (18,(0,-1)), (23,(0,1))]:
            _, gravity = guide.pose(t)
            for actual, target in zip(gravity,expected):
                self.assertAlmostEqual(actual,target)

    def test_transition_is_continuous_and_normalized(self):
        for start, *_ in guide.PHASES[1:]:
            _, before = guide.pose(start-.00001)
            _, after = guide.pose(start+.00001)
            self.assertLess(sum((a-b)**2 for a,b in zip(before,after)),.00001)
        for step in range(240):
            _, (x,y) = guide.pose(step/10)
            self.assertAlmostEqual(x*x+y*y,1)
