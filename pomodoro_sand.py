"""Break-only cellular sand: occupied cells collide and avalanche individually."""
import math
import random
from PIL import Image, ImageDraw

class SandBox:
    WIDTH=134
    HEIGHT=72
    def __init__(self, amount, elapsed):
        self.rng=random.Random(541)
        self.cells=set()
        self.elapsed=elapsed
        self.accumulator=0.
        self.dust=[]
        self.gravity=(0.,1.)
        count=round(amount*self.WIDTH*self.HEIGHT)
        for y in range(self.HEIGHT-1,-1,-1):
            xs=list(range(self.WIDTH));self.rng.shuffle(xs)
            for x in xs:
                if len(self.cells)<count:self.cells.add((x,y))
        self.count=len(self.cells)

    def step(self, amount, elapsed, gravity, paused=False):
        if paused:return self.image()
        dt=max(0,min(.15,elapsed-self.elapsed));self.elapsed=elapsed
        self.accumulator=min(.15,self.accumulator+dt)
        gx,gy=gravity
        # Additional inertia makes abrupt input changes settle, not rotate.
        a=math.atan2(self.gravity[1],self.gravity[0]);b=math.atan2(gy,gx)
        delta=(b-a+math.pi)%(2*math.pi)-math.pi
        a+=delta*min(1,dt*3)
        gx,gy=self.gravity=(math.cos(a),math.sin(a))
        target=round(max(0,min(1,amount))*self.WIDTH*self.HEIGHT)
        # Erode exposed grains instead of cutting a flat line through the pile.
        remove=max(0,len(self.cells)-target)
        if remove:
            dx=round(gx);dy=round(gy)
            exposed=[p for p in self.cells if (p[0]-dx,p[1]-dy) not in self.cells]
            self.rng.shuffle(exposed)
            for x,y in exposed[:remove]:
                self.cells.remove((x,y))
                if self.rng.random()<.35:self.dust.append([x*3.,y*3.,0.])
        directions=[(dx,dy,dx*gx+dy*gy) for dx,dy in ((0,1),(1,1),(-1,1),(1,0),(-1,0),(0,-1),(1,-1),(-1,-1))]
        directions=[d for d in directions if d[2]>.28]
        directions.sort(key=lambda d:d[2],reverse=True)
        while self.accumulator>=.033:
            self.accumulator-=.033
            grains=list(self.cells);self.rng.shuffle(grains)
            moved=set()
            for x,y in grains:
                if (x,y) in moved:continue
                options=directions[:]
                # Randomize equally downhill diagonals to avoid directional bias.
                if self.rng.random()<.5:options.sort(key=lambda d:d[2]+self.rng.uniform(-.18,.18),reverse=True)
                for dx,dy,score in options:
                    q=(x+dx,y+dy)
                    if not (0<=q[0]<self.WIDTH and 0<=q[1]<self.HEIGHT) or q in self.cells:continue
                    # Friction retains rough slopes; unsupported grains fall fast.
                    if score<.8 and self.rng.random()<.55:continue
                    self.cells.remove((x,y));self.cells.add(q);moved.add(q);break
        for p in self.dust:
            p[0]+=dt*65;p[1]-=dt*12;p[2]+=dt
        self.dust=[p for p in self.dust if p[2]<1.5 and p[0]<400][-250:]
        return self.image()

    def image(self):
        small=Image.new('1',(self.WIDTH,self.HEIGHT),0);d=ImageDraw.Draw(small)
        d.point(list(self.cells),fill=1)
        result=small.resize((402,216),Image.Resampling.NEAREST).crop((0,0,400,215))
        mask=Image.new('1',(400,240),0);mask.paste(result,(0,0))
        return mask

# Keep the reference engine available if the native binary is unavailable on a
# different machine. Build: bash scripts/build.sh
PythonSandBox = SandBox
try:
    from pomodoro_sand_fast import SandBox
except (ImportError, OSError):
    import logging
    logging.warning('sand: native engine unavailable; using Python fallback')
