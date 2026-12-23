"""NERVA research screen (not a trained AKARI benchmark).
Run from experiments/akari-rehearsal-checkpoint:
  python validate_research_20261224.py --model /path/model.onnx --bundle /path/unzipped-demo
Dependencies: mujoco==3.3.7 gymnasium==1.2.2 onnxruntime numpy
Model: https://huggingface.co/nvidia/Metatron-v1/resolve/main/demo/model.onnx
Bundle: https://media.githubusercontent.com/media/NVlabs/ProtoMotions/main/demos/metatron/demo.zip
Only the no-action baseline and synthetic model inference are tested. No training.
"""
import argparse, hashlib
from pathlib import Path
parser=argparse.ArgumentParser()
parser.add_argument('--model',type=Path,required=True)
parser.add_argument('--bundle',type=Path,required=True)
args=parser.parse_args()
model_path,bundle=args.model,args.bundle
with model_path.open('rb') as f:
    assert hashlib.file_digest(f,'sha256').hexdigest() == '7180e82cae7ec04ff7766c262d430f57573d93678e025d8a71916885072a0cd4'
import numpy as np, tempfile, pathlib, mujoco, gymnasium as gym, json, time
from nerva.physics_environment import Body, make_asset
p=pathlib.Path(tempfile.mkdtemp());make_asset(p)
e=Body(p,0,training=True,motor_curriculum=True)
print('actual source action/obs',e.action_space.shape,e.observation_space.shape,'dt',e.unwrapped.dt,'terminate',e.unwrapped._terminate_when_unhealthy,'height',e.unwrapped._healthy_z_range)
for pose,q in [('supine',[.7071,0,-.7071,0]),('prone',[.7071,0,.7071,0]),('side',[.7071,.7071,0,0])]:
 for override in (False,True):
  e.unwrapped._terminate_when_unhealthy=not override
  o,i=e.reset(seed=42); x=e.d.qpos.copy();v=np.zeros_like(e.d.qvel);x[2]=.40;x[3:7]=q/np.linalg.norm(q);e.unwrapped.set_state(x,v)
  t0=time.perf_counter()
  for j in range(100):
   o,r,d,t,i=e.step(np.zeros(17,dtype=np.float32))
   if d or t:break
  print(json.dumps(dict(pose=pose,termination_disabled=override,steps=j+1,sim_seconds=(j+1)*e.unwrapped.dt,terminated=d,final_height=float(e.d.qpos[2]))))
e.close()

import json,time, numpy as np, onnxruntime as ort
p=json.load(open(str(bundle/'assets/policy/manifest.json'))); cfg=p['robot_contract']
print('robot contract',[(k,len(v) if isinstance(v,list) else v) for k,v in cfg.items()],flush=True)
opts=ort.SessionOptions();opts.intra_op_num_threads=2;opts.inter_op_num_threads=1
t=time.perf_counter();s=ort.InferenceSession(str(model_path),sess_options=opts,providers=['CPUExecutionProvider']);print('load seconds',time.perf_counter()-t,flush=True)
x={}
for i in s.get_inputs():
 shape=[d if isinstance(d,int) else 1 for d in i.shape]
 print(i.name,i.type,shape,flush=True)
 typ={'tensor(float)':np.float32,'tensor(bool)':bool,'tensor(int64)':np.int64,'tensor(int32)':np.int32}[i.type]
 a=np.zeros(shape,dtype=typ)
 if 'rot' in i.name and a.shape[-1]==4:a[...,3]=1
 x[i.name]=a
x['current_root_pos'][...,2]=.7657;x['noisy_anchor_pos'][...,2]=.7657
for i in range(3): res=s.run(None,x)
dur=[]
for i in range(30):
 t=time.perf_counter();res=s.run(None,x);dur.append((time.perf_counter()-t)*1000)
print('output',[(o.name,a.shape,bool(np.isfinite(a).all()),float(a.min()),float(a.max())) for o,a in zip(s.get_outputs(),res)],flush=True)
print('CPU inference ms','median',np.median(dur),'p95',np.percentile(dur,95),'min',min(dur),'max',max(dur),flush=True)


# Actual reference XML actuator/body mapping.
m=mujoco.MjModel.from_xml_path(str(bundle/'assets/robot/scene.xml'))
actual=[mujoco.mj_id2name(m,mujoco.mjtObj.mjOBJ_ACTUATOR,i) for i in range(m.nu)]
assert actual == cfg['joint_names']
assert all(mujoco.mj_name2id(m,mujoco.mjtObj.mjOBJ_BODY,n)>=0 for n in cfg['body_names'])
print('official G1 XML',m.nq,m.nv,m.nu,m.opt.timestep,'joint order and body names matched')
