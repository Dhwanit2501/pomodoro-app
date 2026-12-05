"""Continuous focus emission: independent births and ballistic trajectories."""
import random

class FocusStream:
    def __init__(self, elapsed):
        self.rng=random.Random()
        self.last=elapsed
        self.next_birth=elapsed
        self.particles=[]
        self.sources_key=None
        self.sources=[]

    def draw(self, draw, glyph, edges, sides, heights, elapsed, paused=False):
        if elapsed < self.last:
            self.last=elapsed;self.next_birth=elapsed;self.particles=[]
        key=(edges,sides)
        if key!=self.sources_key:
            self.sources_key=key
            self.sources=[(x,y,0) for x,y in enumerate(edges) if y>=0]
            self.sources.extend(sides)
            self.glyph_pixels=glyph.convert('L').tobytes()
        if not paused:
            # After a hidden window/stall, discard backlog, not live grains.
            self.next_birth=max(self.next_birth,elapsed-.12)
            while self.next_birth<=elapsed:
                birth=self.next_birth
                self.next_birth+=self.rng.expovariate(170)
                if not self.sources:continue
                x,y,side=self.rng.choice(self.sources)
                if y>=heights[x]-2:continue
                x+=side*1.5;y+=1.5 if not side else .5
                vx=side*self.rng.uniform(8,27)+self.rng.uniform(-5,5)
                vy=self.rng.uniform(3,17)
                self.particles.append((birth,x,y,vx,vy,self.rng.uniform(100,155),1 if self.rng.random()<.8 else 2))
            self.last=elapsed
        alive=[]
        points=[]
        pixels=self.glyph_pixels
        for particle in self.particles:
            birth,x0,y0,vx,vy,g,size=particle
            age=elapsed-birth
            x=x0+vx*age;y=y0+vy*age+.5*g*age*age
            if age<0 or not 0<=x<400 or not 0<=y<215:continue
            ix,iy=int(x),int(y)
            if iy>=heights[ix]:continue
            alive.append(particle)
            if not pixels[iy*400+ix]:
                points.append((ix,iy))
                if size==2:
                    right=min(399,ix+1);bottom=min(214,iy+1)
                    points.extend(((right,iy),(ix,bottom),(right,bottom)))
        if points:draw.point(points,fill=1)
        if not paused:self.particles=alive[-400:]
