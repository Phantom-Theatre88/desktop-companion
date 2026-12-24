from pathlib import Path
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio.v2 as iio
import argparse
a=argparse.ArgumentParser()
a.add_argument('--trace',required=True,type=Path)
a.add_argument('--out',required=True,type=Path)
a.add_argument('--fps',type=int,default=30)
a.add_argument('--after-label',default='AFTER / 512 training steps')
a.add_argument('--before-label',default='BEFORE / 0 updates')
args=a.parse_args()
d=np.load(args.trace)
origin=d['origin']; goal=d['goal']; parents=d['parents']
W,H=1000,560
fontpath='/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
font=lambda size: ImageFont.truetype(fontpath,size)
f12,f15,f20,f26=map(font,(12,15,20,26))
dest=args.out
dest.parent.mkdir(parents=True,exist_ok=True)
def project(v,cx):
    x,y,z=v
    x-=origin[0]; y-=origin[1]
    return (cx+195*(x+.42*y), 440-195*(z+.22*y))
with iio.get_writer(dest,fps=args.fps,codec='libx264',quality=8,pixelformat='yuv420p',macro_block_size=2) as w:
    for i in range(max(len(d['before']),len(d['after']))):
        im=Image.new('RGB',(W,H),'#101820'); p=ImageDraw.Draw(im)
        p.text((32,20),'NERVA / measured physics rollout',font=f26,fill='#f0f5fa')
        p.text((32,55),'SOMA23 - 66 controlled axes | same fallen pose, same XY goal | seed 31',font=f15,fill='#b3c4d2')
        p.line((500,95,500,475),fill='#334653',width=2)
        for label,cx,color,title in [('before',210,'#67b9f3',args.before_label),('after',710,'#f6b664',args.after_label)]:
            x0=cx-175
            p.text((x0,100),title,font=f20,fill=color)
            arr=d[label]; j=min(i,len(arr)-1); xyz=arr[j]
            for dy in [-.7,-.35,0,.35,.7]:
                p.line([project(np.array([origin[0]-0.8,origin[1]+dy,0]),cx),project(np.array([origin[0]+1.35,origin[1]+dy,0]),cx)],fill='#263a49',width=1)
            for dx in [-.5,0,.5,1]:
                p.line([project(np.array([origin[0]+dx,origin[1]-.7,0]),cx),project(np.array([origin[0]+dx,origin[1]+.7,0]),cx)],fill='#263a49',width=1)
            g=project([goal[0],goal[1],0],cx)
            p.ellipse((g[0]-8,g[1]-8,g[0]+8,g[1]+8),outline='#8ddca8',width=3)
            p.text((g[0]-20,g[1]+12),'goal',font=f12,fill='#8ddca8')
            for k,par in enumerate(parents):
                if par>=0:
                    p.line([project(xyz[par].copy(),cx),project(xyz[k].copy(),cx)],fill=color,width=7)
            for q in xyz:
                x,y=project(q.copy(),cx);p.ellipse((x-4,y-4,x+4,y+4),fill='#eef5f7')
            p.text((x0,482),f'root height {xyz[0,2]:.2f} m | t = {j/args.fps:.2f} s',font=f15,fill='#f0f5fa')
        p.text((32,530),'Recorded body positions only; not a rendered AKARI character or successful recovery.',font=f15,fill='#b3c4d2')
        w.append_data(np.asarray(im))
print(dest,dest.stat().st_size)

