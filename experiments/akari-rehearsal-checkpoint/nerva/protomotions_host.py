"""NERVA HoST transfer: same native AMP/PPO, same policy dimensions.
Only the recovery curriculum and research-derived reward components differ.
"""
from dataclasses import fields
from nerva import protomotions_amp as baseline
from nerva.host_curriculum import HostEnvConfig, head_height_reward, upright_reward
from protomotions.envs.mdp_component import MdpComponent
from protomotions.envs.rewards.meta import RewardMeta
from protomotions.envs.rewards.regularization import compute_action_rate_l2, compute_action_smoothness
terrain_config=baseline.terrain_config
scene_lib_config=baseline.scene_lib_config
motion_lib_config=baseline.motion_lib_config
configure_robot_and_simulator=baseline.configure_robot_and_simulator
agent_config=baseline.agent_config
def apply_inference_overrides(configs,args):
    baseline.apply_inference_overrides(configs,args)
    configs.env.assist_fraction=0.0

def env_config(robot_cfg,args):
    e=baseline.env_config(robot_cfg,args)
    # No G1 joint angles, gains, masses or hardcoded motion trajectories.
    bodies=robot_cfg.kinematic_info.body_names
    names=robot_cfg.common_naming_to_robot_body_names
    head=names["head_body_name"][0]
    left=names["all_left_foot_bodies"][0]
    right=names["all_right_foot_bodies"][0]
    ids=dict(head_id=bodies.index(head),left_id=bodies.index(left),right_id=bodies.index(right))
    scale=robot_cfg.default_root_height
    e.reward_components["host_head_height"]=MdpComponent.from_kernel(head_height_reward,meta=RewardMeta(weight=2.5),target_height=1.45*scale,margin=scale,**ids)
    e.reward_components["host_upright"]=MdpComponent.from_kernel(upright_reward,meta=RewardMeta(weight=1.0),height_gate=0.75*scale,**ids)
    e.reward_components["host_action_rate"]=MdpComponent.from_kernel(compute_action_rate_l2,meta=RewardMeta(weight=-0.01))
    e.reward_components["host_command_smoothness"]=MdpComponent.from_kernel(compute_action_smoothness,meta=RewardMeta(weight=-0.01))
    kwargs={f.name:getattr(e,f.name) for f in fields(e) if f.name!="_target_"}
    return HostEnvConfig(**kwargs,assist_threshold=1.15*scale,head_name=head,left_foot_name=left,right_foot_name=right)
