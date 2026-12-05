"""Compiled cellular sand backend; same interface as the Python reference."""
import ctypes as C
import logging
from pathlib import Path
import math
import random
from PIL import Image, ImageDraw

_lib=C.CDLL(str(Path(__file__).resolve().parent/'native/pomodoro_sand-v6.so'))
_u8=C.POINTER(C.c_uint8);_u32=C.POINTER(C.c_uint32)
_lib.sand_step.argtypes=[_u8,_u8,C.c_float,C.c_float,_u32]
_lib.sand_step.restype=C.c_int
_lib.sand_erode.argtypes=[_u8,C.c_int,C.c_float,C.c_float,_u32,C.POINTER(C.c_int),C.c_int]
_lib.sand_erode.restype=C.c_int
_lib.sand_level.argtypes=[_u8,C.c_float,C.c_int,_u32]
_lib.sand_level.restype=C.c_int

class SandBox:
    WIDTH=200
    HEIGHT=108
    def __init__(self,amount,elapsed):
        self.grid=(C.c_uint8*(self.WIDTH*self.HEIGHT))()
        self.count=round(max(0,min(1,amount))*len(self.grid))
        for i in range(len(self.grid)-self.count,len(self.grid)):self.grid[i]=1
        self.energy=(C.c_uint8*len(self.grid))()
        self.seed=C.c_uint32(541)
        self.removed=(C.c_int*len(self.grid))()
        self.elapsed=elapsed;self.accumulator=0.;self.dust=[];self.level_tick=0;self.verify_frames=0
        self.gravity=(0.,1.)
        self.air=[]
        self.flight_gravity=(0.,1.)
        self.random=random.Random(819)

    def toss(self,strength):
        """Transfer surface grains to flight; count includes grid AND air."""
        if self.air:return
        gx,gy=self.gravity
        self.flight_gravity=(gx,gy)
        n=_lib.sand_erode(self.grid,min(220,self.count),gx,gy,C.byref(self.seed),self.removed,len(self.grid))
        strength=max(.3,min(1.,strength))
        for j in range(n):
            idx=self.removed[j];self.energy[idx]=0
            # Vary height and apex time: avoid a synchronized sheet of grains.
            speed=(30+42*strength)*self.random.uniform(.45,1.35)
            spread=self.random.uniform(-23,23)
            self.air.append([idx%self.WIDTH+.5,idx//self.WIDTH+.5,-gx*speed+gy*spread,-gy*speed-gx*spread])

    def fly(self,dt,gx,gy):
        # Hold acceleration fixed for this brief flight. The IMU's dynamic
        # acceleration during a jerk must not steer airborne grains mid-arc.
        gx,gy=self.flight_gravity
        acceleration=180.
        flying=[]
        for x,y,vx,vy in self.air:
            # Subcell stepping prevents fast particles tunnelling through piles.
            steps=max(1,math.ceil((abs(vx)+abs(vy)+acceleration*dt)*dt/.45))
            h=dt/steps;landed=False
            for _ in range(steps):
                # Ballistic integration, not attraction toward a target point.
                nx=x+vx*h+.5*gx*acceleration*h*h
                ny=y+vy*h+.5*gy*acceleration*h*h
                vx+=gx*acceleration*h;vy+=gy*acceleration*h
                wall=not (0<=nx<self.WIDTH and 0<=ny<self.HEIGHT)
                if wall:
                    if nx<0 or nx>=self.WIDTH:
                        vx*=-.25;nx=max(.01,min(self.WIDTH-.01,nx))
                    if ny<0 or ny>=self.HEIGHT:
                        vy*=-.25;ny=max(.01,min(self.HEIGHT-.01,ny))
                    # Only a low-energy contact on the gravity-facing wall
                    # can settle. Other contacts rebound instead of sticking.
                    facing=(nx<.02 and gx<-.5) or (nx>self.WIDTH-.02 and gx>.5) or (ny<.02 and gy<-.5) or (ny>self.HEIGHT-.02 and gy>.5)
                    hit=facing and math.hypot(vx,vy)<10
                else:
                    hit=bool(self.grid[int(ny)*self.WIDTH+int(nx)])
                if hit:
                    # Deposit into nearest free local cell; never overwrite sand.
                    cx=max(0,min(self.WIDTH-1,int(x)));cy=max(0,min(self.HEIGHT-1,int(y)))
                    dest=None
                    for radius in range(4):
                        for oy in range(-radius,radius+1):
                            for ox in range(-radius,radius+1):
                                xx,yy=cx+ox,cy+oy
                                if 0<=xx<self.WIDTH and 0<=yy<self.HEIGHT and not self.grid[yy*self.WIDTH+xx]:
                                    dest=yy*self.WIDTH+xx;break
                            if dest is not None:break
                        if dest is not None:break
                    if dest is not None:
                        self.grid[dest]=1;self.energy[dest]=25;landed=True
                    else:vx*= -.2;vy*= -.2
                    break
                x,y=nx,ny
            if not landed:flying.append([x,y,vx,vy])
        self.air=flying
    def step(self,amount,elapsed,gravity,paused=False):
        if paused:return self.image()
        dt=max(0,min(.1,elapsed-self.elapsed));self.elapsed=elapsed
        self.accumulator=min(.1,self.accumulator+dt)
        # Sensor reader already smooths direction. No second input-delay filter.
        self.gravity=gravity;gx,gy=gravity
        # Safety net first: the erosion target below is driven by this tracked
        # count, so a drifted count would drain the sand ahead of the break
        # timer. Verify once a second and trust the grid over the counter.
        self.verify_frames+=1
        if self.verify_frames>=30:
            self.verify_frames=0
            actual=bytes(self.grid).count(1)+len(self.air)
            if actual!=self.count:
                logging.warning('sand: tracked %d but grid holds %d; resyncing',self.count,actual)
                self.count=actual
        target=round(max(0,min(1,amount))*len(self.grid))
        while self.count>target:
            n=_lib.sand_erode(self.grid,self.count-target,gx,gy,C.byref(self.seed),self.removed,len(self.grid))
            if not n:
                # End-of-break removal also accounts for airborne grains.
                remove=min(self.count-target,len(self.air))
                if remove:del self.air[:remove];self.count-=remove
                break
            self.count-=n
            for j in range(0,n,max(1,n//45)):
                idx=self.removed[j]
                self.energy[idx]=0
                self.dust.append([(idx%self.WIDTH)*2.,(idx//self.WIDTH)*2.,0.,20.+idx%31,-12.-idx%19])
        # Faster physical settling, independently of the display frame rate.
        # 180 cell steps/sec gives up to 360 px/sec, versus the old 90 px/sec.
        # Bound catch-up work so a stalled frame cannot block the input loop.
        steps=0
        while self.accumulator>=1/180 and steps<8:
            self.accumulator-=1/180;steps+=1
            _lib.sand_step(self.grid,self.energy,gx,gy,C.byref(self.seed))
            _lib.sand_level(self.grid,gy,14,C.byref(self.seed))
        self.fly(dt,gx,gy)
        gust=55+25*math.sin(elapsed*1.7)+12*math.sin(elapsed*3.1)
        for p in self.dust:
            p[3]+=(gust-p[3])*min(1,dt*3)
            p[4]+=dt*18
            p[0]+=dt*p[3];p[1]+=dt*p[4];p[2]+=dt
        self.dust=[p for p in self.dust if p[2]<1.5 and p[0]<400][-250:]
        return self.image()
    def image(self):
        # Byte array -> image in C, no per-grain Python drawing.
        small=Image.frombytes('L',(self.WIDTH,self.HEIGHT),bytes(self.grid))
        small=small.point([0]+[255]*255).convert('1')
        visible=small.resize((400,216),Image.Resampling.NEAREST).crop((0,0,400,215))
        mask=Image.new('1',(400,240),0);mask.paste(visible,(0,0))
        draw=ImageDraw.Draw(mask)
        for x,y,_,_ in self.air:
            xx,yy=int(x*2),int(y*2)
            if 0<=xx<400 and 0<=yy<215:draw.rectangle((xx,yy,min(399,xx+1),min(214,yy+1)),fill=1)
        return mask
