"""Local 3D research body for AKARI NERVA; never a hardware controller."""
from pathlib import Path
import xml.etree.ElementTree as ET
import gymnasium as gym
from gymnasium import spaces
import mujoco
import numpy as np

ASSET=Path(gym.__file__).parent/"envs/mujoco/assets/humanoid.xml"
def make_asset(folder):
    tree=ET.parse(ASSET)
    ET.SubElement(tree.find("worldbody"),"geom",
        {"name":"distance_board","type":"box","pos":"0 0 -10","size":".10 1.6 .60",
         "rgba":".7 .3 .15 1","group":"5","condim":"3"})
    tree.write(folder/"humanoid-observation.xml")

class Body(gym.Wrapper):
    """Sensors see pose/contact/rays; no scene map, motion clips, or gait phase."""
    def __init__(self, folder, goal, *, training=False, blind=False, stage="clear"):
        super().__init__(gym.make("Humanoid-v5",xml_file=str(folder/"humanoid-observation.xml")))
        self.goal=goal
        self.training=training
        self.stage=stage
        self.blind=blind
        self.m=self.unwrapped.model
        self.d=self.unwrapped.data
        self.wall=self.m.geom("distance_board").id
        self.floor=self.m.geom("floor").id
        self.feet=[self.m.geom(n).id for n in ("left_foot","right_foot")]
        self.torso=self.m.body("torso").id
        self.group=np.array([0,0,0,0,0,1],dtype=np.uint8)
        self.ray_id=np.zeros(1,dtype=np.int32)
        self.rate=np.zeros(6)
        self.observation_space=spaces.Box(-np.inf,np.inf,shape=(self.m.nq-2+self.m.nv+6,),dtype=np.float32)
        self.action_space=spaces.Box(-1.,1.,shape=self.env.action_space.shape,dtype=np.float32)

    def _sensors(self):
        p=self.d.xpos[self.torso].copy()
        mat=self.d.xmat[self.torso].reshape(3,3)
        rays=[]
        for theta in (-.35,0.,.35):
            local=np.array([np.cos(theta),np.sin(theta),-.42])
            v=mat@(local/np.linalg.norm(local))
            z=mujoco.mj_ray(self.m,self.d,p,v,self.group,True,-1,self.ray_id)
            rays.append(float(z) if z>=0 and self.ray_id[0]==self.wall else 3.)
        feet=[False,False]
        slip=0.
        strike=False
        for c in self.d.contact:
            g1,g2=int(c.geom1),int(c.geom2)
            strike|=self.wall in (g1,g2)
            if self.floor not in (g1,g2):continue
            g=g2 if g1==self.floor else g1
            if g not in self.feet:continue
            idx=self.feet.index(g)
            if feet[idx]:continue
            feet[idx]=True
            mujoco.mj_objectVelocity(self.m,self.d,mujoco.mjtObj.mjOBJ_GEOM,g,self.rate,0)
            velocity=self.rate[3:]+np.cross(self.rate[:3],c.pos-self.d.geom_xpos[g])
            slip+=float(np.linalg.norm(velocity[:2]))
        return rays,feet,slip,strike

    def _obs(self,sensors):
        rays,feet,_,_=sensors
        shown=[1.]*3 if self.blind else [min(3.,r)/3 for r in rays]
        return np.concatenate((self.d.qpos[2:], self.d.qvel,[self.cmd],shown,feet)).astype(np.float32)

    def reset(self,**kw):
        _,info=self.env.reset(**kw)
        self.t=0
        rng=self.unwrapped.np_random
        self.cmd=self.goal
        # Obstacles are environment variation, not commands to the body.
        wall=bool(rng.integers(0,2)) if self.training else self.stage=="obstacle"
        self.task="wall" if wall else "clear"
        x=float(rng.uniform(1.1,2.85)) if self.training else .95
        self.m.geom_pos[self.wall]=[x,0.,.6] if wall else [0.,0.,-10.]
        mujoco.mj_forward(self.m,self.d)
        return self._obs(self._sensors()),info

    def step(self,action):
        _,_,done,trunc,info=self.env.step(action*.4)
        self.t+=1
        sensors=self._sensors()
        rays,feet,slip,strike=sensors
        # Only the environment knows the scoring boundary. The policy must use
        # its own distance observations to anticipate it; no command is changed.
        vx,vy=float(info["x_velocity"]),float(info["y_velocity"])
        clearance=float(self.m.geom_pos[self.wall,0]-.1-self.d.qpos[0]) if self.task=="wall" else 3.
        effective=self.cmd
        if self.task=="wall":
            effective*=float(np.clip((clearance-.65)/.70,0.,1.))
        track=np.exp(-3.5*(vx-effective)**2-1.1*vy**2)
        progress=min(max(vx,-.7),effective)
        upright=float(self.d.xmat[self.torso,8])
        # Physical support and reward terms, not a target posture or trajectory.
        score=(1.4+2.8*track+1.55*progress+.40*upright
               -.12*float(np.square(action).mean())-.23*min(3.,slip)-.18*abs(vy))
        if done:score-=2.7
        if strike:score-=5.0
        info.update(vx=vx,vy=vy,slip=slip,feet=sum(feet),impact=bool(strike),depth=min(rays),
                    active_v=self.cmd,wall_clearance=clearance)
        return self._obs(sensors),float(score),bool(done or strike),trunc,info
