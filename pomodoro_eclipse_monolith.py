"""Dune Eclipse completion artwork; cached native one-bit landscape."""
from functools import lru_cache
import math
import random
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageFilter

@lru_cache(maxsize=12)
def font(size):
    return ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf',size)

def label(d,s,x,y,size,fill=1,center=False):
    f=font(size);b=d.textbbox((0,0),s,font=f)
    d.text((round(x-(b[2]-b[0])/2 if center else x)-b[0],y-b[1]),s,font=f,fill=fill)

@lru_cache(maxsize=2)
def landscape(focus):
    im=Image.new('1',(400,240),0);d=ImageDraw.Draw(im)
    rng=random.Random(301)
    # Dust-halo around the solar disc, sparse stars around the crescent.
    for _ in range(400 if focus else 95):
        x=rng.randrange(8,392);y=rng.randrange(32,180)
        distance=math.hypot(x-200,y-109)
        if not focus or 78<distance<96:d.point((x,y),fill=1)
    if focus:
        d.ellipse((116,29,284,197),fill=1)
        # Lettering is composited above the foreground below.
    else:
        d.ellipse((87,31,255,199),fill=1)
        d.ellipse((100,30,266,196),fill=0)
        # Keep the wording on a calm section of sky.
        d.rectangle((166,84,356,117),fill=0)
        # Lettering is composited above the foreground below.
    # Overlapping dunes obscure the lower half of the sun/moon. Dithered
    # slopes are fixed so the artwork never flickers or incurs per-frame work.
    for row in range(3):
        heights=[round(130+row*19+10*math.sin(x/66+row*1.5)+4*math.sin(x/115-row)) for x in range(400)]
        d.polygon([(0,190)]+list(enumerate(heights))+[(399,190)],fill=0)
        d.line(list(enumerate(heights)),fill=1,width=1)
        for x in range(400):
            for depth in range(1,13):
                y=heights[x]+depth
                if y<188 and rng.random()<.40*(1-depth/14):d.point((x,y),fill=1)
    d.rectangle((0,0,399,27),fill=0)
    label(d,'S E D I M E N T',16,13,10)
    d.rectangle((0,190,399,239),fill=0)
    if focus:
        sky=Image.new('1',(400,240),0)
        ImageDraw.Draw(sky).ellipse((53,28,347,300),fill=1)
        im.paste(sky.crop((0,28,400,127)),(0,28))
    s='DONE' if focus else 'AGAIN?'
    f=font(90);b=f.getbbox(s)
    letters=Image.new('L',(b[2]-b[0]+8,b[3]-b[1]+8),0)
    ImageDraw.Draw(letters).text((4-b[0],4-b[1]),s,font=f,fill=255)
    letters=letters.crop(letters.getbbox()).filter(ImageFilter.MaxFilter(3))
    letters=letters.resize((244 if focus else 322,66 if focus else 62),Image.Resampling.LANCZOS).point(lambda v:255 if v>110 else 0).convert('1')
    x=(400-letters.width)//2;y=64 if focus else 66
    mask=Image.new('1',(400,240),0);mask.paste(letters,(x,y))
    halo=mask.convert('L').filter(ImageFilter.MaxFilter(7)).convert('1')
    im.paste(1 if focus else 0,(0,0),halo)
    im.paste(0 if focus else 1,(0,0),mask)
    shifted=Image.new('1',letters.size,0);shifted.paste(letters,(2,2))
    edge=ImageChops.subtract(letters,shifted)
    inset=Image.new('1',letters.size,0);inset.paste(edge,(3,3))
    inset=ImageChops.logical_and(inset,letters)
    im.paste(1 if focus else 0,(x,y),inset)
    return im

def render(app,now):
    focus=app.phase=='focus'
    im=landscape(focus).copy();d=ImageDraw.Draw(im)
    sessions=getattr(app,'sessions',0)
    filled=sessions%4
    if focus and sessions and not filled:filled=4
    for i in range(4):
        x=340+i*11;d.rectangle((x,14,x+4,18),outline=1,fill=int(i<filled))
    count=getattr(app,'completion_countdown',lambda _:None)(now)
    action=(f'BREAK IN {count}' if count is not None else 'PRESS TO START BREAK') if focus else 'PRESS WHEN READY'
    label(d,action,16,198,11)
    # A calibrated horizon echoes the timer without adding fake controls.
    for x in range(286,385,5):d.line((x,202,x,205),fill=1)
    return im.tobytes()
