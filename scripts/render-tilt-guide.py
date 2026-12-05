"""Offline, scripted product illustration plus production break sand.
Requires the native build. No SDK, services, hardware or app window are used.
Run from the repository: python3 scripts/render-tilt-guide.py
"""
import importlib.util
import json
import math
import sys
from pathlib import Path
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pomodoro_ui import render, font
from pomodoro_sand_fast import SandBox
spec = importlib.util.spec_from_file_location('animations', ROOT / 'scripts/render-animations.py')
demo = importlib.util.module_from_spec(spec)
spec.loader.exec_module(demo)
FPS, HZ, SECONDS = 12, 60, 24
SPEED = 4  # Four simulated seconds per GIF second, explicitly labelled.
# Screen coordinates: +x right, +y bottom. These are injected vectors,
# not measured IMU axes. Angle interpolation keeps gravity unit length.
PHASES = [
    (0, 2, 'LEVEL', 'Resting at the bottom', math.pi/2),
    (2, 6, 'LOWER LEFT EDGE', 'Sand gathers LEFT', math.pi),
    (6, 10, 'LOWER RIGHT EDGE', 'Sand gathers RIGHT', 0),
    (10, 14, 'TILT TOWARD YOU', 'Near edge down: sand to BOTTOM', math.pi/2),
    (14, 19, 'TILT AWAY FROM YOU', 'Far edge down: sand to TOP', -math.pi/2),
    (19, 24, 'RETURN TO LEVEL', 'Gravity resets: sand settles at BOTTOM', math.pi/2),
]


def pose(t):
    index = next(i for i, p in enumerate(PHASES) if t < p[1])
    start, end, title, hint, target = PHASES[index]
    previous = PHASES[max(0, index-1)][4]
    u = min(1, (t-start)/.8)
    u = u*u*(3-2*u)
    delta = (target-previous+math.pi) % (2*math.pi)-math.pi
    a = previous+delta*u
    return index, (math.cos(a), math.sin(a))


def distribution(box):
    points = [(i % box.WIDTH, i // box.WIDTH) for i, v in enumerate(box.grid) if v]
    n = len(points)
    return dict(count=n, cx=round(sum(x for x,y in points)/n/(box.WIDTH-1),4),
                cy=round(sum(y for x,y in points)/n/(box.HEIGHT-1),4),
                left=round(sum(x<box.WIDTH/2 for x,y in points)/n,4),
                top=round(sum(y<box.HEIGHT/2 for x,y in points)/n,4))


def validate(stats):
    assert stats[1]['left'] > .85, stats[1]
    assert stats[2]['left'] < .15, stats[2]
    assert stats[3]['top'] < .15, stats[3]
    assert stats[4]['top'] > .85, stats[4]
    assert stats[5]['top'] < .15 and abs(stats[5]['cx']-.5)<.08, stats[5]


def arrow(d, a, b):
    d.line((a,b), fill='#55d9c0', width=5)
    angle = math.atan2(b[1]-a[1], b[0]-a[0])
    d.polygon([b, (b[0]-16*math.cos(angle-.5),b[1]-16*math.sin(angle-.5)),
               (b[0]-16*math.cos(angle+.5),b[1]-16*math.sin(angle+.5))], fill='#55d9c0')


def main():
    photo = Image.open(ROOT/'docs/media/lapis-one-pamir.png').convert('RGBA')
    photo = photo.crop(photo.getbbox())
    photo.thumbnail((340,240), Image.Resampling.LANCZOS)
    app = demo.make_app('break')
    # Start with 35% of a real fifteen-minute break's sand remaining.
    app.total_seconds = 900
    app.elapsed = 585
    render(app, now=0)
    assert isinstance(app._sand_box, SandBox), 'Build native engine first'
    # Two seconds of unshown level settling, at the same 60 Hz physics rate.
    for step in range(120):
        app.elapsed = 585+(step+1)/HZ
        render(app, now=step/HZ)
    frames, stats = [], []
    for step in range(SECONDS*HZ*SPEED):
        t = step/(HZ*SPEED)
        phase, gravity = pose(t)
        app.elapsed = 587+t*SPEED
        app.sand_gravity = gravity
        raw = render(app, now=t)
        if step+1 == int(PHASES[phase][1]*HZ*SPEED):
            stats.append(dict(phase=PHASES[phase][2], **distribution(app._sand_box)))
        if step % (HZ*SPEED//FPS):
            continue
        im = Image.new('RGB',(1000,650),'#101b29')
        d = ImageDraw.Draw(im)
        def text(x,y,s,size=18,color='#ecf2f8'):
            d.text((x,y),s,font=font(size),fill=color)
        text(32,22,'Tilt Lapis. Watch the sand settle.',32)
        text(32,67,'SCRIPTED OFFLINE ANIMATION  /  native sand physics at 4x speed',17,'#55d9c0')
        text(32,111,'01  ILLUSTRATED DEVICE',16,'#a7b9cb')
        text(466,111,'02  ENLARGED SANDBOX LAYER',16,'#a7b9cb')
        gx, gy = gravity
        # Positive PIL rotation lowers the left edge. Pitch is only a 2D
        # squash/rotation approximation; arrows and captions define the edge.
        pitches = [0, 0, 0, 1, -1, 0]
        u = min(1, (t-PHASES[phase][0])/.8)
        u = u*u*(3-2*u)
        pitch = pitches[max(0,phase-1)]*(1-u)+pitches[phase]*u
        device = photo.resize((photo.width,round(photo.height*(1-.12*pitch))),Image.Resampling.LANCZOS)
        device = device.rotate(-gx*14+pitch*3,Image.Resampling.BICUBIC,expand=True)
        im.paste(device,(225-device.width//2,270-device.height//2),device)
        d = ImageDraw.Draw(im)
        if phase in (1,2):
            x = 60 if phase == 1 else 389
            arrow(d,(x,210),(x,315))
        elif phase in (3,4):
            arrow(d,(388,270),(388,350 if phase==3 else 185))
        else:
            d.line((75,377,365,377),fill='#55d9c0',width=3)
        sandbox = app._sand_box.image().crop((0,0,400,215)).convert('RGB')
        im.paste(sandbox.resize((500,269),Image.Resampling.NEAREST),(466,151))
        d.rectangle((465,150,966,420),outline='#657a8e',width=1)
        text(466,430,PHASES[phase][2],24,'#55d9c0')
        text(466,465,PHASES[phase][3],19)
        text(32,415,'Original product screen retained',16,'#a7b9cb')
        # Unmodified full production frame, displayed separately at half size.
        full = Image.frombytes('1',(400,240),raw).convert('RGB')
        im.paste(full.resize((200,120),Image.Resampling.NEAREST),(32,447))
        text(247,463,'Full break renderer',15)
        text(247,487,'Same simulation',15,'#a7b9cb')
        text(247,511,'Countdown intact',15,'#a7b9cb')
        text(466,510,'Sandbox above omits timer text for clarity.',16,'#a7b9cb')
        text(466,536,'Screen axes: left/right and top/bottom.',16,'#a7b9cb')
        for i in range(6):
            d.rounded_rectangle((32+i*158,588,176+i*158,593),radius=2,
                                fill='#55d9c0' if i==phase else '#34465a')
        text(32,611,'Pamir.ai product image | 2D motion illustration | Not physical tilt or firmware verification',16,'#a7b9cb')
        # Fixed palette avoids temporal color flicker and bounds file size.
        frames.append(im.quantize(palette=PALETTE,dither=Image.Dither.NONE))
    validate(stats)
    out = ROOT/'docs/pomodoro-lapis-tilt-sandbox.gif'
    # GIF durations are centiseconds: 80/80/90 ms gives exactly 12 fps.
    frames[0].save(out,save_all=True,append_images=frames[1:],
                   duration=[80,80,90]*(len(frames)//3),loop=0,optimize=False,disposal=1)
    report = dict(seconds=SECONDS,frames=len(frames),fps=FPS,physics_hz=HZ,
                  playback_speed=SPEED, warmup_seconds=2,phase_end_distributions=stats)
    (ROOT/'docs/media/tilt-validation.json').write_text(json.dumps(report,indent=2)+chr(10))
    print(json.dumps(report,indent=2))


PALETTE = Image.new('P',(1,1))
PALETTE.putpalette([v for r in range(6) for g in range(6) for b in range(6)
                   for v in (r*51,g*51,b*51)] + [v for k in range(40) for v in (round(k*255/39),)*3])
if __name__ == '__main__':
    main()
