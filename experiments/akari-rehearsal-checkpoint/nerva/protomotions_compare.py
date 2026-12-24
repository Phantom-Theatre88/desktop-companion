"""Paired physical rollout: same fallen state and Brain XY, two checkpoints.
Only measured MuJoCo state is recorded. No animation, no scripted movement.
"""
import argparse, json
from pathlib import Path
import numpy as np
import torch
from lightning.fabric import Fabric
from protomotions.utils.experiment_configs import load_experiment_configs_from_checkpoint
from protomotions.utils.component_builder import build_env_from_configs
from protomotions.utils.hydra_replacement import get_class
from nerva.protomotions_native import BrainTargetConfig, apply_brain_target

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--before", type=Path, required=True)
    p.add_argument("--after", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--steps", type=int, default=300)
    p.add_argument("--seed", type=int, default=31)
    a=p.parse_args()
    assert a.steps > 0
    assert a.before.parent == a.after.parent
    configs=load_experiment_configs_from_checkpoint(a.before)
    configs.env.recovery_reset.recovery_prob=1.0
    configs.env.control_components["target"].command_source=BrainTargetConfig()
    fabric=Fabric(accelerator="cpu", devices=1, strategy="auto")
    fabric.launch()
    fabric.seed_everything(a.seed)
    env=build_env_from_configs(configs,fabric.device)
    agent=get_class(configs.agent._target_)(config=configs.agent,env=env,fabric=fabric,root_dir=a.before.parent)
    agent.setup(training=False)
    ids=torch.tensor([0],device=fabric.device)
    env.reset(ids,sample_flat=True)
    sim=env.simulator
    origin=sim.data.qpos[:3].copy()
    goal=origin[:2]+np.array([1.0,0.0])
    apply_brain_target(env,ids,goal[None,:])
    env.observe(ids)
    snapshot=env.save_state()
    initial_pose=sim.data.qpos.copy()
    body_count=sim._num_robot_bodies
    parents=sim.model.body_parentid[1:1+body_count].copy()-1
    results={}
    traces={}
    for label,ckpt in [("before",a.before),("after",a.after)]:
        agent.load(ckpt,load_env=False,load_training_state=False,for_inference=True)
        agent.eval()
        env.restore_state(snapshot)
        np.testing.assert_allclose(sim.data.qpos,initial_pose,atol=1e-6)
        xyz=[sim.data.xpos[1:1+body_count].copy()]
        root=[sim.data.qpos[:3].copy()]
        actions=[]
        done=False
        with torch.no_grad():
            for step in range(a.steps):
                agent.pre_collect_step(step)
                obs=agent.add_agent_info_to_obs(env.get_obs())
                action=agent.evaluator._policy_action(agent.obs_dict_to_tensordict(obs))
                if not torch.isfinite(action).all():
                    raise RuntimeError("non-finite policy output")
                _,_,dones,_,_=env.step(action)
                actions.append(action.cpu().numpy()[0].copy())
                xyz.append(sim.data.xpos[1:1+body_count].copy())
                root.append(sim.data.qpos[:3].copy())
                if bool(dones[0]):
                    done=True
                    break
        xyz=np.array(xyz); root=np.array(root); actions=np.array(actions)
        assert np.isfinite(xyz).all()
        distances=np.linalg.norm(root[:,:2]-goal,axis=1)
        results[label]=dict(steps=len(actions),terminated=done,initial_root_height=float(root[0,2]),
            max_root_height=float(root[:,2].max()),final_root_height=float(root[-1,2]),
            initial_distance=float(distances[0]),final_distance=float(distances[-1]),min_distance=float(distances.min()),
            action_dimensions=actions.shape[1], varying_action_dimensions=int((np.ptp(actions,axis=0)>1e-5).sum()))
        traces[label]=xyz
    a.out.mkdir(parents=True,exist_ok=True)
    np.savez_compressed(a.out/"measured_rollouts.npz",parents=parents,goal=goal,origin=origin,**traces)
    (a.out/"metrics.json").write_text(json.dumps(dict(seed=a.seed,steps_requested=a.steps,goal_xy=goal.tolist(),results=results),indent=2))
    print(json.dumps(results,indent=2))
    env.close()
if __name__=="__main__":
    main()
