"""Offline synthetic states only. No hardware APIs or real saved state."""
import sys
from pathlib import Path
from types import SimpleNamespace
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from PIL import Image
from pomodoro_ui import render
root = Path(__file__).resolve().parents[1]
for name, state, phase, remaining in [('ready','ready','focus',900), ('focus','paused','focus',450), ('break','paused','break',150), ('complete','complete','focus',0)]:
    app = SimpleNamespace(state=state, phase=phase, selected_minutes=15, sessions=1,
        total_seconds=900 if phase=='focus' else 300, remaining=lambda: remaining,
        settings={'breathing_cue':True}, completed_at=100, completion_countdown=lambda _: None)
    Image.frombytes('1', (400,240), render(app, now=100)).save(root / 'docs' / f'pomodoro-{name}.png')
