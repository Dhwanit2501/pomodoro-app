/* Compact, bounded cellular sand. Each grain moves at most once per tick. */
#include <stdint.h>
#include <stdlib.h>
#include <math.h>
#define W 200
#define H 108
#define N (W*H)
static uint32_t next(uint32_t *s){*s^=*s<<13;*s^=*s>>17;*s^=*s<<5;return *s;}
int sand_step(uint8_t *a, uint8_t *energy, float gx,float gy,uint32_t *seed){
 uint8_t moved[N]={0};
 int dx[8]={0,1,-1,1,-1,0,1,-1},dy[8]={1,1,1,0,0,-1,-1,-1};
 float score[8];int order[8];
 /* Normalize diagonals: otherwise they score as strongly as straight
    travel during a horizontal tilt, exaggerating streaks. */
 for(int i=0;i<8;i++){score[i]=(dx[i]*gx+dy[i]*gy)*((dx[i]&&dy[i])?.70710678f:1.f);order[i]=i;}
 /* Only eight directions sorted once per tick, never per grain. */
 for(int i=1;i<8;i++){int j=i,v=order[i];while(j>0&&score[order[j-1]]<score[v]){order[j]=order[j-1];j--;}order[j]=v;}
 /* Snapshot occupied cells and shuffle individually, not entire rows.
    The destination stamp prevents a grain moving twice in the same tick. */
 int active[N],count=0;
 for(int i=0;i<N;i++)if(a[i])active[count++]=i;
 for(int i=count-1;i>0;i--){int j=next(seed)%(i+1);int tmp=active[i];active[i]=active[j];active[j]=tmp;}
 int changes=0;
 for(int z=0;z<count;z++){
   int idx=active[z],x=idx%W,y=idx/W;
   if(!a[idx]||moved[idx])continue;
   int e=energy[idx];
   int primary=order[0];
   int px=x+dx[primary],py=y+dy[primary];
   int supported=px<0||px>=W||py<0||py>=H||a[py*W+px];
   /* Persistent motion energy: unsupported grains accelerate; impacts
      dissipate energy. Static friction exceeds sliding friction. */
   e=supported?(e*3/5):(e+18>255?255:e+18);
   energy[idx]=(uint8_t)e;
   if(!supported && next(seed)%256>(unsigned)(100+e>255?255:100+e))continue;
   int local[8];for(int i=0;i<8;i++)local[i]=order[i];
   int rolled=0;
   /* Only the equally steep pair needs randomising. Rewriting the whole order
      for every grain cost more than the rest of the update combined. */
   if(next(seed)&1){int t=local[1];local[1]=local[2];local[2]=t;}
   for(int i=0;i<8;i++){
    int k=local[i];if(score[k]<=.28f)continue;
    int xx=x+dx[k], yy=y+dy[k];
    if(xx<0||xx>=W||yy<0||yy>=H)continue;
    int dest=yy*W+xx;if(a[dest])continue;
    if(score[k]<.8f){
     /* Tumbling down a slope. Heavy static friction kept a tilted wedge
        standing after the device was set flat again, so sloping grains roll
        readily while deeply buried grains stay put. */
     int resistance=supported?(e<35?68:42):20;
     if(next(seed)%100<(unsigned)resistance)continue;
    }
    a[idx]=0;a[dest]=1;
    energy[idx]=0;energy[dest]=(uint8_t)e;
    moved[dest]=1;changes++;rolled=1;break;
   }
   /* Roll sideways off a slope when the cell below the destination is empty.
      Without this, a pile relaxes at most one grain per surface step per
      tick, which leaves the wedge from a previous tilt standing for minutes
      after the device is set flat again. On level ground the neighbouring
      cell below is occupied, so the surface stays put. */
   if(!rolled && supported && fabsf(gy)>.97f && next(seed)%100<34){
    int side=(next(seed)&1)?1:-1;
    int sx=x+side;
    /* A free neighbour at the same level means a slope, so roll onto it and
       let gravity take over next tick. On level ground that cell holds the
       neighbouring grain, so the surface stays put. */
    if(sx>=0&&sx<W&&!a[y*W+sx]){
     a[idx]=0;a[y*W+sx]=1;
     energy[idx]=0;energy[y*W+sx]=(uint8_t)e;
     moved[y*W+sx]=1;changes++;
    }
   }
 }
 return changes;
}
/* Free-surface levelling. The cellular step moves only a few thousand grains
   per second, so a wedge left by a previous tilt would take minutes to relax.
   Near-vertical gravity has a level equilibrium surface, so relax the height
   profile (a 1-D sandpile pass), then realise the change by moving individual
   grains. Transfers are atomic: a grain is taken only when a destination
   column has room for it, so the total count can never change, even upside
   down where some columns are already full at the far end. */
static int top_grain(uint8_t *a,int x,int at_bottom){
 /* The grain that leaves first: the one furthest from the supporting wall. */
 if(at_bottom){for(int y=0;y<H;y++)if(a[y*W+x])return y;}
 else{for(int y=H-1;y>=0;y--)if(a[y*W+x])return y;}
 return -1;
}
static int add_grain(uint8_t *a,int x,int at_bottom){
 /* Extend the pile from the supporting wall, else use any free cell. */
 int top=-1,bot=-1;
 for(int y=0;y<H;y++)if(a[y*W+x]){if(top<0)top=y;bot=y;}
 if(top<0){a[(at_bottom?H-1:0)*W+x]=1;return 1;}
 if(at_bottom){if(top>0){a[(top-1)*W+x]=1;return 1;}}
 else{if(bot<H-1){a[(bot+1)*W+x]=1;return 1;}}
 for(int y=0;y<H;y++)if(!a[y*W+x]){a[y*W+x]=1;return 1;}
 return 0;
}
int sand_level(uint8_t *a,float gy,int passes,uint32_t *seed){
 /* Only when the device is essentially flat: a real tilt must still gather
    sand on the low side, which the cellular step already does well. */
 if(gy<.97f&&gy>-.97f)return 0;
 int at_bottom=gy>0;
 int h[W],orig[W],delta[W];
 int maxdiff=0;
 for(int x=0;x<W;x++){
  int n=0;for(int y=0;y<H;y++)n+=a[y*W+x]!=0;
  h[x]=orig[x]=n;
  if(x){int d=orig[x-1]-orig[x];if(d<0)d=-d;if(d>maxdiff)maxdiff=d;}
 }
 /* A level bed only gets a light touch, keeping a sandy surface cheaply; an
    uneven one is levelled hard. */
 int limit=maxdiff>=2?95:8;
 int count=maxdiff>=2?passes:1;
 for(int pass=0;pass<count;pass++){
  int forward=!(pass&1);
  for(int k=0;k<W-1;k++){
   int i=forward?k:W-2-k,j=i+1;
   if(h[i]>h[j]&&(h[i]-h[j]>=2||(int)(next(seed)%100)<limit)){h[i]--;h[j]++;}
   else if(h[j]>h[i]&&(h[j]-h[i]>=2||(int)(next(seed)%100)<limit)){h[j]--;h[i]++;}
  }
 }
 /* Givers hold a surplus to hand out; receivers take from the nearest giver. */
 int stack_col[W],stack_left[W],sp=0,moved=0;
 for(int x=0;x<W;x++){
  delta[x]=h[x]-orig[x];
  if(delta[x]<0){stack_col[sp]=x;stack_left[sp]=-delta[x];sp++;}
 }
 if(!sp)return 0;
 for(int x=0;x<W;x++){
  int want=delta[x];
  while(want>0&&sp>0){
   if(stack_left[sp-1]<=0){sp--;continue;}
   int p=stack_col[sp-1];
   int y=top_grain(a,p,at_bottom);
   if(y<0){sp--;continue;}
   if(!add_grain(a,x,at_bottom))break;   /* receiver has no room left */
   a[y*W+p]=0;
   stack_left[sp-1]--;moved++;want--;
  }
 }
 return moved;
}
int sand_erode(uint8_t *a,int requested,float gx,float gy,uint32_t *seed,int *removed,int capacity){
 int dx=gx>.38f?1:gx<-.38f?-1:0,dy=gy>.38f?1:gy<-.38f?-1:0;
 if(!dx&&!dy)dy=1;
 int candidates[N],n=0;
 for(int y=0;y<H;y++)for(int x=0;x<W;x++)if(a[y*W+x]){
  int xx=x-dx,yy=y-dy;
  if(xx<0||xx>=W||yy<0||yy>=H||!a[yy*W+xx])candidates[n++]=y*W+x;
 }
 int count=requested<n?requested:n;if(count>capacity)count=capacity;
 for(int i=0;i<count;i++){int j=i+next(seed)%(n-i);int t=candidates[i];candidates[i]=candidates[j];candidates[j]=t;a[candidates[i]]=0;removed[i]=candidates[i];}
 return count;
}
