"""HoST-inspired recovery skill training for the existing NERVA AMP/PPO.
Source: Sage-PhysicalAI/HoST, legged_gym/legged_gym/envs/base/host_ground.py
(_reward_head_height, _reward_orientation, update_force_curriculum, step).
MIT, Copyright (c) 2025 OpenRobotLab. Body-neutral adaptation, not full HoST.
HumanUP (Apache-2.0) g1waist_up.py regularization scale step_height is an
independent candidate; not claimed as implemented here.
"""
from dataclasses import dataclass
import math
import numpy as np
import torch
from protomotions.envs.base_env.config import EnvConfig
from protomotions.envs.base_env.env import BaseEnv
from protomotions.envs.context_views import EnvContext

def gaussian_lower(value, lower, margin):
    # Equivalent to HoST's tolerance(value, (lower, inf), margin, 0.1).
    return torch.exp(math.log(0.1)*((lower-value).clamp_min(0)/margin).square())

def head_clearance(pos, head_id, left_id, right_id):
    return pos[:,head_id,2] - (pos[:,left_id,2] + pos[:,right_id,2])*0.5

def head_height_reward(pos=EnvContext.current.rigid_body_pos, *, head_id, left_id, right_id, target_height, margin):
    return gaussian_lower(head_clearance(pos,head_id,left_id,right_id),target_height,margin)

def upright_reward(rot=EnvContext.current.root_rot, pos=EnvContext.current.rigid_body_pos, *, head_id,left_id,right_id, height_gate):
    # ProtoMotions uses xyzw; gravity projected onto body Z is -up_z.
    upright=1-2*(rot[:,0].square()+rot[:,1].square())
    # Gate by head clearance so lying on the back cannot be rewarded as standing.
    gate=(head_clearance(pos,head_id,left_id,right_id)/height_gate).clamp(0,1)
    return gaussian_lower(upright,0.8,1.0)*gate

@dataclass
class HostEnvConfig(EnvConfig):
    _target_: str = "nerva.host_curriculum.HostEnv"
    assist_fraction: float = 0.6
    assist_decrement: float = 0.1
    assist_threshold: float = 1.1
    head_name: str = "Head"
    left_foot_name: str = "LeftFoot"
    right_foot_name: str = "RightFoot"

def next_assistance(fraction, decrement, final_clearance, threshold):
    # HoST reduces external assistance only after achieving the physical milestone.
    return max(0.0, fraction-decrement) if final_clearance > threshold else fraction

class HostEnv(BaseEnv):
    """CPU MuJoCo training adapter. No joint animation; force never in evaluation."""
    def __init__(self, *args, **kwargs):
        config=kwargs.get("config",args[0] if args else None)
        if not 0 <= config.assist_fraction <= 0.65 or not 0 < config.assist_decrement <= 0.65:
            raise ValueError("unsafe simulation curriculum settings")
        self.assist_level=float(config.assist_fraction)
        self.curriculum_log=[]
        super().__init__(*args, **kwargs)
        sim=self.simulator
        if sim.__class__.__name__ != "MujocoSimulator" or sim.num_envs != 1:
            raise RuntimeError("HoST force adapter currently supports single MuJoCo simulation only")
        self.root_body_id=1
        self.head_id=sim.model.body(config.head_name).id
        self.left_id=sim.model.body(config.left_foot_name).id
        self.right_id=sim.model.body(config.right_foot_name).id
        self.body_weight=float(sim.model.body_mass[1:1+sim._num_robot_bodies].sum()*abs(sim.model.opt.gravity[2]))
        self.force_steps=0
    def step(self, action):
        sim=self.simulator
        # Simulation-only upward force on root; HoST optional no_orientation mode.
        # Never write joint targets or modify the policy's action.
        if np.any(sim.data.xfrc_applied[self.root_body_id]):
            raise RuntimeError("unexpected external force on root")
        force=self.assist_level*self.body_weight if int(self.progress_buf[0]) >= 5 else 0.0
        sim.data.xfrc_applied[self.root_body_id,2]=force
        try:
            result=super().step(action)
        finally:
            sim.data.xfrc_applied[self.root_body_id,2]=0.0
        self.force_steps += int(force>0)
        if bool(result[2][0]):
            xy=sim.data.xpos
            height=float(xy[self.head_id,2]-(xy[self.left_id,2]+xy[self.right_id,2])*0.5)
            old=self.assist_level
            self.assist_level=next_assistance(old,self.config.assist_decrement,height,self.config.assist_threshold)
            self.curriculum_log.append([height,old,self.assist_level])
        return result
    def get_state_dict(self):
        d=super().get_state_dict()
        d["host_curriculum"]={"assist_level":self.assist_level,"force_steps":self.force_steps,"episodes":self.curriculum_log.copy()}
        return d
    def load_state_dict(self,state_dict):
        super().load_state_dict(state_dict)
        s=state_dict.get("host_curriculum")
        if s:
            self.assist_level=float(s["assist_level"]) if self.config.assist_fraction > 0 else 0.0; self.force_steps=int(s["force_steps"]); self.curriculum_log=list(s["episodes"])
