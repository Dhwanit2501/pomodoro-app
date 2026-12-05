#!/usr/bin/env python3
"""Write a user unit only on explicit --install. Never start/stop services."""
import argparse
import importlib.util
import os
from pathlib import Path
import sys

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument('--install', action='store_true', help='write unit, refusing existing files')
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
for name in ('PIL', 'dbus_fast', 'lapis_sdk'):
    if importlib.util.find_spec(name) is None:
        parser.error(f'{name} unavailable to {sys.executable}; configure Python/PYTHONPATH first')
if not (root / 'native/pomodoro_sand-v6.so').is_file():
    parser.error('run scripts/build.sh first')
if not Path('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf').is_file():
    parser.error('install Liberation Sans Bold at the documented system font path')
# Quote systemd values and escape specifiers; reject line injection.
def quote(value):
    if any(c in value for c in '\n\r\0'):
        parser.error('unsupported control character in path/environment')
    return '"' + value.replace('\\', '\\\\').replace('"', '\\"').replace('%', '%%') + '"'
unit = '\n'.join([
    '[Unit]', 'Description=Sediment Pomodoro for Lapis', 'After=default.target', '',
    '[Service]', 'Type=simple', 'Environment=PYTHONUNBUFFERED=1',
    'Environment=' + quote('PYTHONPATH=' + os.environ.get('PYTHONPATH', '')),
    'WorkingDirectory=' + quote(str(root)),
    'ExecStart=' + quote(sys.executable) + ' ' + quote(str(root / 'lapis_pomodoro_app.py')),
    'Restart=always', 'RestartSec=3', '', '[Install]', 'WantedBy=default.target', ''
])
config = Path(os.environ.get('XDG_CONFIG_HOME', str(Path.home() / '.config')))
target = config / 'systemd/user/lapis-pomodoro.service'
if args.install:
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open('x') as out:
        out.write(unit)
    print(f'Wrote {target}. No service was started or stopped.')
    print('When ready: systemctl --user daemon-reload')
    print('Then: systemctl --user enable --now lapis-pomodoro.service')
else:
    print(f'# Dry run only. Would write {target}')
    print(unit)
