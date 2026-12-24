"""Paired, unaided held-out physical eval of NERVA checkpoints.
Same baseline env, same state snapshot and Brain goal per seed; no train-time forces.
"""
import argparse,json
from pathlib import Path
import numpy as np
import torch
from lightning.fabric import Fabric
from protomotions.utils.experiment_configs import load_experiment_configs_from_checkpoint
from protomotions.utils.component_builder import build_env_from_configs
from protomotions.utils.hydra_replacement import get_class
from nerva.protomotions_native import BrainTargetConfig,apply_brain_target

def evaluate(args,seed):
    cfg=load_experiment_configs_from_checkpoint(args.control)
    cfg.motion_lib.motion_file=str(args.motions)
    assert cfg.env._target_=="protomotions.envs.base_env.env.BaseEnv"
    cfg.env.recovery_reset.recovery_prob=1.0
    cfg.env.control_components["target"].command_source=BrainTargetConfig()
    fabric=Fabric(accelerator="cpu",devices=1,strategy="auto")
    fabric.launch()
    fabric.seed_everything(seed)
    env=build_env_from_configs(cfg,fabric.device)
    agent=get_class(cfg.agent._target_)(config=cfg.agent,env=env,fabric=fabric,root_dir=args.control.parent)
    agent.setup(training=False)
    ids=torch.tensor([0],device=fabric.device)
    env.reset(ids,sample_flat=True)
    s=env.simulator
    origin=s.data.qpos[:3].copy()
    goal=origin[:2]+np.array([1.0,0.0])
    apply_brain_target(env,ids,goal[None,:]);env.observe(ids)
    saved=env.save_state();q=s.data.qpos.copy()
    body_count=s._num_robot_bodies
    parents=s.model.body_parentid[1:1+body_count].copy()-1
    names=cfg.robot.common_naming_to_robot_body_names
    h=s.model.body(names["head_body_name"][0]).id
    left={s.model.body(n).id for n in names["all_left_foot_bodies"]}
    right={s.model.body(n).id for n in names["all_right_foot_bodies"]}
    lf=s.model.body(names["all_left_foot_bodies"][0]).id
    rf=s.model.body(names["all_right_foot_bodies"][0]).id
    scale=cfg.robot.default_root_height
    traces={};results={}
    def sense():
        p=s.data.xpos
        clearance=float(p[h,2]-(p[lf,2]+p[rf,2])/2)
        upright=float(s.data.xmat[1,8])
        contacts=set()
        for c in s.data.contact[:s.data.ncon]:
            b1,b2=(s.model.geom_bodyid[c.geom1],s.model.geom_bodyid[c.geom2])
            if b1==0:contacts.add(int(b2))
            if b2==0:contacts.add(int(b1))
        support=bool(contacts & left) and bool(contacts & right)
        hip=float(s.data.qpos[2])
        stable=(hip>=0.8*scale and clearance>=1.15*scale and upright>=0.8 and support and np.linalg.norm(s.data.qvel[:3])<=0.35)
        return clearance,upright,hip,stable
    for label,ckpt in [("previous",args.previous),("before",args.control),("after",args.host)]:
        agent.load(ckpt,load_env=False,load_training_state=False,for_inference=True)
        agent.eval();env.restore_state(saved)
        np.testing.assert_allclose(s.data.qpos,q,atol=1e-6)
        xyz=[s.data.xpos[1:1+body_count].copy()]
        root=[s.data.qpos[:3].copy()];actions=[];measure=[sense()];work=0.
        consecutive=0;best_stable=0
        with torch.no_grad():
            for step in range(args.steps):
                assert not np.any(s.data.xfrc_applied), "evaluation is not unaided"
                agent.pre_collect_step(step)
                act=agent.evaluator._policy_action(agent.obs_dict_to_tensordict(agent.add_agent_info_to_obs(env.get_obs())))
                assert torch.isfinite(act).all()
                _,_,dones,_,_=env.step(act)
                actions.append(act.cpu().numpy()[0].copy())
                xyz.append(s.data.xpos[1:1+body_count].copy())
                root.append(s.data.qpos[:3].copy()); measure.append(sense())
                work+=float(np.abs(s.data.qfrc_actuator[6:]*s.data.qvel[6:]).sum())/30.
                consecutive=consecutive+1 if measure[-1][3] else 0
                best_stable=max(best_stable,consecutive)
                if bool(dones[0]):break
        measure=np.asarray(measure);actions=np.asarray(actions);root=np.asarray(root)
        traces[label]=np.asarray(xyz)
        assert np.isfinite(traces[label]).all()
        results[label]=dict(steps=len(actions),initial_hip=float(root[0,2]),max_hip=float(root[:,2].max()),final_hip=float(root[-1,2]),max_head_clearance=float(measure[:,0].max()),final_head_clearance=float(measure[-1,0]),stable_seconds=best_stable/30.,standing_success=best_stable>=30,goal_distance=float(np.linalg.norm(root[-1,:2]-goal)),action_rate_rms=float(np.sqrt(np.mean(np.diff(actions,axis=0)**2))),absolute_joint_work_estimate_j=work,force_free=True)
    args.out.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(args.out/f"seed_{seed}.npz",parents=parents,goal=goal,origin=origin,**traces)
    env.close()
    return results

def main():
    p=argparse.ArgumentParser()
    for k in ["previous","control","host","motions","out"]:p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--seeds",nargs="+",type=int,default=[31,47,99,132])
    p.add_argument("--steps",type=int,default=255)
    a=p.parse_args();results={}
    for seed in a.seeds:
        results[str(seed)]=evaluate(a,seed)
        (a.out/"metrics.json").write_text(json.dumps(results,indent=2))
        print(json.dumps({seed:results[str(seed)]},indent=2),flush=True)
if __name__=="__main__":main()
