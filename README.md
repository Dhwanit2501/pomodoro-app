# Sediment Pomodoro for Lapis

A 400 x 240 monochrome timer with procedural sand, dune completion artwork, focus/rest cycles, session dots, persistence, optional chime and motion-reactive breaks. Requires a compatible Lapis device, not a desktop GUI.

## Features

- **Focus timer:** falling sand animates while you work and freezes when paused.
- **Interactive breaks:** the screen becomes a sandbox. Tilt your Lapis to move the sand while the break timer runs, on supported firmware with motion input.
- **Focus and rest cycles:** choose a focus duration, then take a 5-minute break or a 15-minute break after every fourth focus session.
- **Session tracking:** dots show completed focus sessions. Resetting the timer does not clear them.
- **Completion screen:** dune artwork marks the end of a session, with an optional chime.
- **Saved state:** timer and session state persist locally.

## Offline previews

Synthetic states rendered from source, not device screenshots. Focus and break examples are paused. No hardware was used.

| Ready | Focus (paused) |
| --- | --- |
| ![Ready](docs/pomodoro-ready.png) | ![Focus](docs/pomodoro-focus.png) |
| Break (paused) | Complete |
| ![Break](docs/pomodoro-break.png) | ![Complete](docs/pomodoro-complete.png) |

## Running sand demos

During an active focus timer, grains fall continuously from the countdown digits
onto the growing sand landscape. Pausing freezes the particle animation.
During a running break, **tilt your Lapis** to move the sand around the sandbox;
the optional IMU reader supplies gravity to the cellular sand simulation while
the countdown continues. Without IMU input, sand uses normal downward gravity.

| Active focus: falling grains | Active break: scripted tilt |
| --- | --- |
| ![Running focus with falling sand, offline demo](docs/pomodoro-focus-falling-sand.gif) | ![Running break sandbox, offline scripted tilt demo](docs/pomodoro-break-scripted-tilt.gif) |

These eight-second GIFs use the actual renderer and sand simulation with running
synthetic timers. The break demo injects scripted gravity at the motion API's
`sand_gravity` interface. These are offline demos, not physical captures or
hardware verification; physical tilt direction and firmware remain unverified.
Regenerate both with the build dependencies below:

```sh
python3 scripts/render-animations.py
```

The script seeds focus emission, advances physics at 60 Hz and exports at 20 fps.
Build the native engine first for the illustrated result; the slower Python
fallback can produce a different sand pattern. No hardware or services are used.

## Controls

Use the **fingerprint sensor** for these gestures. No knob is required.

| Control | Action |
| --- | --- |
| Swipe up/down | Increase/decrease the focus duration while ready |
| Tap once | Start, pause, or resume the timer |
| Double-tap | Reset the timer without clearing completed session dots |
| Triple-tap | Clear the completed session dots |
| Long-press | Open or close the app window on supported firmware |
| Tilt your Lapis during a running break | Move the sand around the sandbox |

Duration changes are ignored during a session. Long-press availability depends on firmware. The app does not claim the physical Home/Up/Down buttons.

Focus presets: 1, 5, 10, 15, 30, 45, 60, 90 and 120 minutes. Breaks last 5 minutes, or 15 after every fourth focus. Focus completion starts a break after 5 seconds by default; starting another focus is deliberate.

## Build and offline tests

Requires Linux, Python 3.13, a C99 compiler, Pillow and Liberation Sans Bold at `/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf`. Validation used Python 3.13.5 and Pillow 13.0.0. Dependencies and fonts are not bundled.

```sh
bash scripts/build.sh
python3 -m unittest discover -s tests -v
python3 scripts/render-previews.py
```

The build compiles native C to the library name used by the loader and generates a two-note WAV. Generated binaries/audio are not committed. Python sand is a slower fallback. This is a repeatable source build, not a pinned or bit-for-bit reproducible OS environment.

## User service

Runtime needs device-provided lapis_sdk (checked availability: 0.3.5), dbus-fast (4.0.4), Lapis daemon and D-Bus permissions. Optional audio needs aplay and a supported Denali speaker. The installer does not change permissions.

Use a supported device Python environment or set PYTHONPATH to its SDK, dbus-fast and Pillow site-packages directories. Do not copy Nix store paths from other machines. Keep the checkout in its final location before generating the unit.

```sh
# Read-only dry run with dependency checks:
python3 scripts/install-user-service.py
# Explicit installation, refusing an existing unit:
python3 scripts/install-user-service.py --install
# Activation, performed by you when ready:
systemctl --user daemon-reload
systemctl --user enable --now lapis-pomodoro.service
```

The installer never starts, stops or enables services. It records the interpreter and PYTHONPATH; regenerate deliberately if those change. Logs go to the user journal. To uninstall later, explicitly disable/stop the service, remove its unit and reload the user manager.

State lives in `~/.local/state/lapis-pomodoro/`. Optional `pomodoro-settings.json` beside source accepts boolean `chime`, `breathing_cue` and `auto_start_breaks` keys, all defaulting to true. Personal settings and state are excluded.

## Source and limitations

This follows working source named by the installed user unit, including Sediment UI and Dune Eclipse completion artwork. It is not the preserved stable ZIP. Inspection was read-only; the user manager was inaccessible, so active runtime identity was not confirmed.

Offline tests cover running focus emission, pause stability, scripted break tilt, deterministic focus frames, transitions, persistence recovery, duration bounds, nine rendered states and native sand conservation/erosion. No app launch, hardware, audio, motion, input or service installation was tested for publication. Audio was previously unresolved; firmware compatibility and physical behavior remain unverified.

See [credits and licensing status](ASSET_CREDITS.md). No license has been selected for original project code.
