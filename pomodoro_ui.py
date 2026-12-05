"""SEDIMENT: time leaves a landscape. Native 400x240 1-bit renderer.
Pure presentation; elapsed timer time drives motion and pause freezes it.
The bottom 25 pixels remain reserved for system chrome.
"""
from functools import lru_cache
import math
import random
import time
from PIL import Image, ImageDraw, ImageFont, ImageChops, ImageFilter
from pomodoro_sand import SandBox
from pomodoro_focus_particles import FocusStream
from pomodoro_eclipse_monolith import render as eclipse_completion

@lru_cache(maxsize=32)
def font(size):
    return ImageFont.truetype('/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf', size)

@lru_cache(maxsize=128)
def text_mask(s,size):
    f=font(size)
    b=ImageDraw.Draw(Image.new('1',(1,1))).textbbox((0,0),s,font=f)
    mask=Image.new('1',(max(1,b[2]-b[0]),max(1,b[3]-b[1])),0)
    ImageDraw.Draw(mask).text((-b[0],-b[1]),s,font=f,fill=1)
    return mask,b[0]

def text(d,s,x,y,size=12,center=False,fill=1):
    mask,left=text_mask(s,size)
    # Preserve original ink positioning, including the font's left bearing.
    d.bitmap((round(x-mask.width/2 if center else x)+left,round(y)),mask,fill=fill)

@lru_cache(maxsize=24)
def glyphs(label,ready=False):
    size=103 if not ready else 96
    probe=ImageDraw.Draw(Image.new('1',(1,1)))
    while probe.textbbox((0,0),label,font=font(size))[2]>372:size-=1
    im=Image.new('1',(400,240),0);d=ImageDraw.Draw(im)
    text(d,label,200,60,size,True)
    # Native byte searches replace tens of thousands of Pillow getpixel calls
    # on every second change. Transpose once so each column is contiguous.
    raster=im.convert('L')
    columns=raster.transpose(Image.Transpose.TRANSPOSE).tobytes()
    edges=[]
    for x in range(400):
        y=columns.rfind(b'\xff',x*240+58,x*240+145)
        edges.append(y-x*240 if y>=0 else -1)
    pixels=raster.tobytes()
    sides=[]
    for y in range(62,140,2):
        row=pixels[y*400:(y+1)*400]
        start=0
        while True:
            x=row.find(b'\xff',start)
            if x<0:break
            end=row.find(b'\x00',x)
            if end<0:end=400
            if x>=3 and row[x-3:x]==b'\x00'*3:sides.append((x,y,-1))
            if end<=397 and row[end:end+3]==b'\x00'*3:sides.append((end-1,y,1))
            start=end
            if start>=400:break
    return im,tuple(edges),tuple(sides)

_rng=random.Random(72)
PARTICLES=tuple((_rng.randrange(28,374),_rng.random(),_rng.uniform(.7,1.5),_rng.randrange(1,3)) for _ in range(115))
SIDE_PARTICLES=tuple((side,_rng.random(),_rng.uniform(.65,1.25),_rng.uniform(7,32),_rng.randrange(1,3)) for side in (-1,1) for _ in range(32))

HUMPS=tuple(math.exp(-((x-111)/89)**2)*30+math.exp(-((x-283)/76)**2)*40-22 for x in range(400))

@lru_cache(maxsize=8)
def terrain_mask(heights):
    mask=Image.new('1',(400,240),0);draw=ImageDraw.Draw(mask)
    # Native raster transform replaces 400 separate Python drawing calls.
    columns=b''.join(b'\x00'*top+b'\xff'*(215-top) for top in heights)
    raster=Image.frombytes('L',(215,400),columns).transpose(Image.Transpose.TRANSPOSE)
    mask.paste(raster.convert('1'),(0,0))
    return mask

def terrain_frame(amount):
    base=215*(1-amount);relief=math.sin(math.pi*amount)
    heights=tuple(max(0,min(215,round(base-h*relief))) for h in HUMPS)
    return terrain_mask(heights),heights

def dune_offset(s, amount):
    return math.sin(math.pi*amount)*(9*math.sin(s/47+.8)+5*math.sin(s/23)+2*math.sin(s/9+1.4))

def tilted_sand(amount, gravity):
    """Clip a box by gravity; conserve filled area as the device rotates."""
    gx,gy=gravity
    length=math.hypot(gx,gy)
    if length<.05:gx,gy=0.,1.
    else:gx,gy=gx/length,gy/length
    def surface(level):
        points=[]
        for s in range(-470,471,4):
            q=level+dune_offset(s,amount)
            points.append((gy*s+gx*q,-gx*s+gy*q))
        points.extend([(gy*470+gx*700,-gx*470+gy*700),(-gy*470+gx*700,gx*470+gy*700)])
        mask=Image.new('1',(400,240),0);draw=ImageDraw.Draw(mask)
        draw.polygon(points,fill=1);draw.rectangle((0,215,399,239),fill=0)
        return mask
    lo,hi=-490.,490.
    for _ in range(12):
        mid=(lo+hi)/2;mask=surface(mid)
        # Mode '1' pixels drawn with fill=1 occupy histogram bin 1, not
        # necessarily 255. Count every nonzero bin to handle both encodings.
        histogram=mask.histogram()
        area=sum(histogram[1:])
        if area>amount*400*215:lo=mid
        else:hi=mid
    level=(lo+hi)/2
    mask=surface(level)
    if amount<=0:mask=Image.new('1',(400,240),0)
    elif amount>=1:ImageDraw.Draw(mask).rectangle((0,0,399,214),fill=1)
    return mask,(gx,gy),level

@lru_cache(maxsize=2)
def completion_base(focus):
    word=Image.new('1',(400,240),0)
    text(ImageDraw.Draw(word),'DONE' if focus else 'AGAIN?',200,72,114 if focus else 91,True)
    if focus:
        im=Image.new('1',(400,240),1)
        protected=word.convert('L').filter(ImageFilter.MaxFilter(19)).convert('1')
        strata=Image.new('1',(400,240),0);d=ImageDraw.Draw(strata)
        for j in range(20):
            d.line([(x,round(43+j*7+7*math.sin(x/62+j*.11)+3*math.sin(x/27-j*.2))) for x in range(400)],fill=1)
        im=ImageChops.logical_xor(im,ImageChops.subtract(strata,protected))
        im=ImageChops.logical_xor(im,word);d=ImageDraw.Draw(im)
        d.rectangle((0,0,399,35),fill=1)
        d.rectangle((0,187,399,214),fill=1)
        text(d,'YOU MADE TIME COUNT.',200,166,12,True,0)
    else:
        im=word.copy();d=ImageDraw.Draw(im)
        text(d,'NOTHING TO CARRY.',200,43,12,True)
    text(d,'S E D I M E N T',16,14,10,False,0 if focus else 1)
    d.rectangle((0,215,399,239),fill=0)
    return im

_ribbon_rng=random.Random(41)
COMPLETION_GRAINS=tuple((_ribbon_rng.uniform(-60,420),_ribbon_rng.uniform(9,25),_ribbon_rng.uniform(-11,27)) for _ in range(210))

def completion_frame(app,now):
    focus=app.phase=='focus'
    im=completion_base(focus).copy();d=ImageDraw.Draw(im)
    if focus:
        text(d,f'{app.sessions:02d} / FOCUS COMPLETE',263,14,10,False,0)
        count=getattr(app,'completion_countdown',lambda _:None)(now)
        action=f'LET GO IN {count}' if count is not None else 'PRESS TO START BREAK'
    else:
        start=getattr(app,'completed_at',None)
        t=max(0,now-start) if start is not None else 0
        points=[]
        for origin,speed,offset in COMPLETION_GRAINS:
            x=(origin+t*speed)%440-20
            y=166+offset-14*math.sin(x/85+t*.15)
            if 0<=x<400 and 148<=y<190:points.append((int(x),int(y)))
        if points:d.point(points,fill=1)
        action='PRESS WHEN YOU ARE READY'
    text(d,action,200,197,12 if focus else 11,True,0 if focus else 1)
    return im.tobytes()

def render(app,now=None):
    now=time.monotonic() if now is None else now
    if app.state=='complete':
        return eclipse_completion(app,now)
    state=app.state;phase=getattr(app,'phase','focus');focus=phase=='focus'
    remaining=max(0,app.remaining());total=max(1,app.total_seconds)
    elapsed=max(0,total-remaining);p=max(0,min(1,elapsed/total))
    recovery=getattr(app,'resume_pending',False);paused=state=='paused' or recovery
    t=elapsed # never wall time: a paused session is a perfectly still frame
    im=Image.new('1',(400,240),0);d=ImageDraw.Draw(im)
    text(d,'S E D I M E N T',16,13,11)
    sessions=getattr(app,'sessions',0);filled=sessions%4
    if state=='complete' and focus and sessions and not filled:filled=4
    for i in range(4):
        x=340+i*11
        d.rectangle((x,14,x+4,18),outline=1,fill=int(i<filled))
    caption='MAKE SOMETHING OF THIS TIME' if state=='ready' else 'YOUR PLACE IS SAVED' if recovery else 'LET THE DUST SETTLE' if paused else 'LEAVE SOMETHING BEHIND' if focus else 'LET THE WEIGHT GO'
    text(d,caption,200,35,10,True)
    amount=0 if state=='ready' else (1 if focus else 0) if state=='complete' else p if focus else 1-p
    # Break physics replaces the landscape entirely; don't draw a discarded
    # landscape first. Focus masks rebuild only when a pixel boundary changes.
    if not focus and state in ('running','paused'):
        sand=None;heights=None
    else:
        sand,heights=terrain_frame(amount)
    interactive=not focus and state in ('running','paused') and getattr(app,'sand_motion_available',False)
    gravity=(0.,1.);level=0.
    box=None
    if not focus and state in ('running','paused'):
        key=(phase,sessions,total)
        box=getattr(app,'_sand_box',None)
        if box is None or getattr(app,'_sand_key',None)!=key or elapsed<box.elapsed:
            box=SandBox(amount,elapsed)
            app._sand_box=box;app._sand_key=key
        impulse=getattr(app,'sand_toss',None)
        if impulse is not None and not paused:
            app.sand_toss=None
            if time.monotonic()-impulse[0]<.3 and hasattr(box,'toss'):
                box.toss(impulse[1])
        sand=box.step(amount,elapsed,getattr(app,'sand_gravity',(0.,1.)),paused)
        interactive=True
    if state=='complete':
        # Completion belongs to the same material world as the timer.
        # Don't invert this illustration against a full-screen progress mask.
        sand=Image.new('1',(400,240),0)
        d.rectangle((0,31,399,189),fill=0)
        text(d,'EVERY GRAIN COUNTED' if focus else 'SPACE FOR SOMETHING NEW',200,35,10,True)
        # Etched hourglass, filled on arrival, empty after releasing the break.
        d.rounded_rectangle((23,60,130,67),radius=2,fill=1)
        d.rounded_rectangle((23,167,130,174),radius=2,fill=1)
        d.line([(32,70),(37,93),(68,116),(37,144),(32,163)],fill=1,width=2)
        d.line([(121,70),(116,93),(85,116),(116,144),(121,163)],fill=1,width=2)
        d.line((29,72,29,161),fill=1)
        d.line((124,72,124,161),fill=1)
        if focus:
            d.polygon([(39,162),(48,145),(69,128),(82,134),(98,145),(114,162)],fill=1)
            for row in range(3):
                yy=151+row*4
                for x in range(48,108):
                    if (x+row*3)%9<3:d.point((x,yy+round(math.sin(x/13))),fill=0)
        else:
            d.line([(41,161),(58,159),(77,162),(97,160),(111,162)],fill=1)
        # Independent drifting specks: no flashing or full-screen transition.
        drift=now-getattr(app,'completed_at',now) if getattr(app,'completed_at',None) is not None else now
        for i in range(14):
            x=43+(i*29)%66
            y=76+int((i*13+drift*(7+i%5))%30)
            d.point((x,y),fill=1)
        text(d,'FOCUS' if focus else 'REST',158,64,37)
        text(d,'SETTLED.' if focus else 'RELEASED.',158,104,33)
        detail=f'{sessions} SESSION'+('S' if sessions!=1 else '')+' BANKED' if focus else 'YOUR NEXT SESSION AWAITS'
        text(d,detail,159,148,10)
        text(d,'LET THE WEIGHT GO.' if focus else 'MAKE SOMETHING OF IT.',159,169,10)
        d.line((16,185,384,185),fill=1)
        countdown=getattr(app,'completion_countdown',lambda _:None)(now)
        action=f'BREAK IN {countdown}s' if countdown is not None else 'PRESS FOR BREAK' if focus else 'PRESS TO FOCUS'
    else:
        ready=state=='ready'
        secs=math.ceil(remaining)
        label=str(app.selected_minutes) if ready else f'{secs//60:02d}:{secs%60:02d}'
        glyph,edges,sides=glyphs(label,ready)
        # Composite without erasing the masthead.
        im.paste(1,(0,0),glyph);d=ImageDraw.Draw(im)
        if not ready and focus:
            stream=getattr(app,'_focus_stream',None)
            key=(sessions,total)
            if stream is None or getattr(app,'_focus_stream_key',None)!=key or elapsed<stream.last:
                stream=FocusStream(elapsed)
                app._focus_stream=stream;app._focus_stream_key=key
            stream.draw(d,glyph,edges,sides,heights,elapsed,paused)
        if not ready and not focus and 0<p<1:
            for x,seed,speed,size in PARTICLES:
                u=(seed+t*.27*speed)%1
                if focus:
                    if edges[x]<0:continue
                    start=edges[x]+2
                    if start>=heights[x]:continue
                    y=start+(heights[x]-start)*u*u
                    xx=x+math.sin(t*2+seed*30)*u*3
                else:
                    if box is not None:
                        continue # Real eroded grains below supply the wind.
                    if interactive:
                        gx,gy=gravity
                        # Emit from the gravity-aligned free surface; grains
                        # still drift away while the overall amount decreases.
                        if abs(gy)>=abs(gx):
                            bx=x;by=(level-gx*bx)/gy
                        else:
                            by=seed*214;bx=(level-gy*by)/gx
                        tangent=gy*bx-gx*by
                        relief=dune_offset(tangent,amount)
                        bx+=gx*relief;by+=gy*relief
                        # Wind moves along the surface, with only a small lift:
                        # a sideways gust, not normal-direction evaporation.
                        travel=u*u*150
                        lift=8*u+9*math.sin(math.pi*u)
                        xx=bx+gy*travel-gx*lift
                        y=by-gx*travel-gy*lift
                    else:
                        xx=(x+u*u*100)%400;y=heights[x]-u*43
                if 0<=y<215 and 0<=xx<400:
                    d.rectangle((int(xx),int(y),int(xx)+size-1,min(214,int(y)+size-1)),fill=1)
        if box is not None:
            for particle in box.dust:
                x,y,age=particle[:3]
                if 0<=x<400 and 0<=y<190:
                    d.point((int(x),int(y)),fill=1)
        if ready:
            text(d,'MINUTES',200,141,10,True)
            text(d,'−',43,90,22,True);text(d,'+',357,90,22,True)
            text(d,'TURN / SWIPE TO SET',200,169,10,True)
        elif not focus and app.settings.get('breathing_cue',True):
            cue='REST IS PART OF IT' if paused else 'BREATHE IN' if elapsed%10<4 else 'BREATHE OUT'
            # Reserve a clean pocket above the dunes for the breathing cue.
            d.rectangle((119,135,281,148),fill=0)
            text(d,cue,200,137,10,True)
        action='PRESS TO BEGIN' if ready else 'PRESS TO RESUME' if paused else 'PRESS TO PAUSE'
    text(d,action,200,195,10,True)
    text(d,'2 TAPS RESET / 3 TAPS DOTS',16,208,7)
    text(d,'HOLD EXIT',339,208,7)
    # Invert text against the rising sand, preserving readability even when
    # the surface crosses a digit. Leave the system toolbar untouched.
    im=ImageChops.logical_xor(im,sand)
    frame=im.tobytes()
    assert len(frame)==12000
    return frame
