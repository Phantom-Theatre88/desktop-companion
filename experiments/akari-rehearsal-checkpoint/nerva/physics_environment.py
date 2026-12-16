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


def upward_floor_reaction(contacts):
    summed={"left":0.,"right":0.}
    for sample in contacts:
        summed[sample["foot"]]+=float(sample["force_world_n"][2])
    return summed


def excessive_load_cost(upward, body_weight_n):
    # Adapt G1's excess-force criterion, not its body-specific 500 N cutoff.
    # 1.5 bodyweights/foot is a diagnostic training trial, not a real safety limit.
    return sum(max(0.,newtons/body_weight_n-1.5) for newtons in upward.values())

class Body(gym.Wrapper):
    """Sensors see pose/contact/rays; no scene map, motion clips, or gait phase."""
    def __init__(self, folder, goal, *, training=False, blind=False, stage="clear", load_study=False, motor_curriculum=False, natural_model=None, learning_context=None):
        super().__init__(gym.make("Humanoid-v5",xml_file=str(folder/"humanoid-observation.xml")))
        self.goal=goal
        self.training=training
        self.stage=stage
        self.load_study=load_study
        self.motor_curriculum=motor_curriculum
        self.balance_assist=0.
        self.natural_model=natural_model
        self.learning_context=learning_context or ()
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
        self.weight_n=float(mujoco.mj_getTotalmass(self.m)*np.linalg.norm(self.m.opt.gravity))
        self.observation_space=spaces.Box(-np.inf,np.inf,shape=(self.m.nq-2+self.m.nv+6+len(self.learning_context),),dtype=np.float32)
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

    def floor_reactions(self):
        """Solver contact vectors: force exerted by the floor ON each foot."""
        contacts=[]
        wrench=np.zeros(6)
        for index,c in enumerate(self.d.contact):
            geoms=(int(c.geom1),int(c.geom2))
            if self.floor not in geoms or c.efc_address<0:continue
            foot=geoms[1] if geoms[0]==self.floor else geoms[0]
            if foot not in self.feet:continue
            mujoco.mj_contactForce(self.m,self.d,index,wrench)
            direction=1. if geoms[0]==self.floor else -1.
            world=direction*(c.frame.reshape(3,3).T @ wrench[:3])
            if not np.isfinite(world).all() or np.linalg.norm(world)<.01:continue
            contacts.append({"foot":("left","right")[self.feet.index(foot)],
                             "origin_m":c.pos.tolist(),"force_world_n":world.tolist()})
        return contacts

    def _obs(self,sensors):
        rays,feet,_,_=sensors
        shown=[1.]*3 if self.blind else [min(3.,r)/3 for r in rays]
        return np.concatenate((self.d.qpos[2:], self.d.qvel,[self.cmd],shown,feet,self.learning_context)).astype(np.float32)

    def reset(self,**kw):
        _,info=self.env.reset(**kw)
        self.t=0
        self.start_height=float(self.d.xpos[self.torso,2])
        rng=self.unwrapped.np_random
        self.cmd=self.goal
        # Obstacles are environment variation, not commands to the body.
        wall=(bool(rng.integers(0,2)) if self.training and not self.motor_curriculum
              else self.stage=="obstacle")
        if self.motor_curriculum:
            # Learn to use the body across physical variations, without demonstration commands.
            self.m.geom_friction[self.floor,0]=float(rng.uniform(.72,1.15)) if self.training else 1.24
            self.d.qvel[:6]+=rng.uniform(-.035,.035,size=6) if self.training else rng.uniform(-.065,.065,size=6)
        self.task="wall" if wall else "clear"
        x=float(rng.uniform(1.1,2.85)) if self.training else .95
        self.m.geom_pos[self.wall]=[x,0.,.6] if wall else [0.,0.,-10.]
        mujoco.mj_forward(self.m,self.d)
        return self._obs(self._sensors()),info

    def natural_features(self,feet):
        # Same feature order must be used for independently reviewed physical
        # examples. Root height, torso-up, linear velocity, hinge positions/
        # rates, and contact. Absolute position and movement names are absent.
        return np.concatenate(([self.d.xpos[self.torso,2]],self.d.xmat[self.torso].reshape(3,3)[:,2],
                               self.d.qvel[:3],self.d.qpos[7:],self.d.qvel[6:],feet))

    def set_balance_assist(self,amount):
        if not self.training and amount!=0.:
            raise ValueError("evaluation cannot use an external support force")
        self.balance_assist=float(np.clip(amount,0.,1.))

    def step(self,action):
        a=self.balance_assist
        if a:
            # An external training harness, never a joint target or propulsive force.
            q=self.d.xmat[self.torso].reshape(3,3)[:,2]
            angular=self.d.qvel[3:6]
            error=np.cross(q,[0.,0.,1.])
            wrench=self.d.xfrc_applied[self.torso]
            wrench[1]=-a*self.weight_n*np.clip(.12*self.d.qvel[1],-.16,.16)
            wrench[2]=a*self.weight_n*np.clip(1.6*(self.start_height-self.d.xpos[self.torso,2])
                                              -.15*self.d.qvel[2],0.,.26)
            wrench[3:5]=a*self.weight_n*np.clip(.42*error[:2]-.075*angular[:2],-.23,.23)
        try:
            _,_,done,trunc,info=self.env.step(action*.4)
        finally:
            if a:self.d.xfrc_applied[self.torso]=0.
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
        # Actuator work, not reward for one fixed pose. Add an efficiency
        # bonus only while doing useful, human-like movement.
        effort=float(np.dot(np.abs(self.d.actuator_force),np.abs(self.d.actuator_velocity)))
        natural=None
        if self.natural_model is not None:
            from .natural_experience import reward_for_experience
            natural=self.natural_model.outcome_probability(self.natural_features(feet))
            if natural is None:
                raise RuntimeError("Step 0.1 refuses to train with an unavailable naturalness signal")
            acceptable,efficient=reward_for_experience(natural_probability=natural,
                task_progress=float(track) if not (done or strike) else 0.,
                efficiency=float(1./(1.+effort/100.)))
            # Keep safety terms and necessary task feedback; task attainability
            # and efficiency cannot yield a reward for an unnatural shortcut.
            score=(score if natural>=.70 else min(0.,score))+acceptable+.3*efficient
        info.update(natural_probability=natural,actuator_work_j=effort*self.unwrapped.dt)
        upward=upward_floor_reaction(self.floor_reactions())
        excess=excessive_load_cost(upward,self.weight_n)
        if self.load_study:score-=.35*excess
        if done:score-=8.0 if self.motor_curriculum else 2.7
        if strike:score-=5.0
        info.update(floor_reaction_up_n=upward,excess_load_cost=excess)
        info.update(vx=vx,vy=vy,slip=slip,feet=sum(feet),impact=bool(strike),depth=min(rays),
                    active_v=self.cmd,wall_clearance=clearance)
        return self._obs(sensors),float(score),bool(done or strike),trunc,info
