"""Deterministic offline demos using the production renderer and sand engines.

No SDK, IMU, services, saved state or hardware are accessed. Scripted gravity
enters at the same sand_gravity interface as pomodoro_motion.motion_loop.
"""
import math
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image, ImageDraw
from pomodoro_focus_particles import FocusStream
from pomodoro_ui import render, font

ROOT = Path(__file__).resolve().parents[1]
FPS = 20
SECONDS = 8
SIMULATION_FPS = 60


def scripted_gravity(seconds):
    # Smooth down -> right -> left -> down, not recorded physical motion.
    angle = 1.15 * math.sin(2 * math.pi * seconds / SECONDS)
    return math.sin(angle), math.cos(angle)


def make_app(phase):
    total = 900 if phase == 'focus' else 300
    elapsed = 270 if phase == 'focus' else 180
    app = SimpleNamespace(state='running', phase=phase, selected_minutes=15,
                          sessions=1, total_seconds=total, elapsed=elapsed,
                          settings={'breathing_cue': True},
                          sand_gravity=(0., 1.), sand_motion_available=False)
    app.remaining = lambda: app.total_seconds - app.elapsed
    if phase == 'focus':
        # Seed this demo only; normal runtime emission stays independent.
        app._focus_stream = FocusStream(elapsed)
        app._focus_stream.rng.seed(541)
        app._focus_stream_key = (app.sessions, total)
    return app


def frames(phase):
    app = make_app(phase)
    start = app.elapsed
    result = []
    for step in range(SECONDS * SIMULATION_FPS):
        seconds = step / SIMULATION_FPS
        app.elapsed = start + seconds
        if phase == 'break':
            app.sand_gravity = scripted_gravity(seconds)
        raw = render(app, now=seconds)
        if step % (SIMULATION_FPS // FPS):
            continue
        im = Image.frombytes('1', (400, 240), raw)
        draw = ImageDraw.Draw(im)
        label = ('OFFLINE DEMO / RUNNING FOCUS' if phase == 'focus'
                 else 'OFFLINE DEMO / SCRIPTED TILT')
        # Demo annotation only, within the renderer's reserved chrome area.
        draw.text((10, 222), label, font=font(10), fill=1)
        result.append(im)
    return result


def main():
    for phase, name in [('focus', 'pomodoro-focus-falling-sand.gif'),
                        ('break', 'pomodoro-break-scripted-tilt.gif')]:
        images = frames(phase)
        path = ROOT / 'docs' / name
        path.parent.mkdir(exist_ok=True)
        images[0].save(path, save_all=True, append_images=images[1:],
                       duration=1000 // FPS, loop=0, disposal=2, optimize=False)
        print(f'{path}: {len(images)} frames, {SECONDS}s, {FPS} fps')


if __name__ == '__main__':
    main()
