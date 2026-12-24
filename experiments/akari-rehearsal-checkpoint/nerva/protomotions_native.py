"""NERVA's local adapter to the published ProtoMotions learning implementation.

Run the unmodified upstream trainer, with our experiment configuration. No
network logging, motion files remain local; no physical hardware entry point.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import os
import subprocess
import sys

UPSTREAM_COMMIT = "ad3be4df7d0841c30d2cb1e26d2a60262ce43b6d"
UPSTREAM_SOURCE = "https://github.com/NVlabs/ProtoMotions"
# Check the exact source files that determine this backend's algorithm contract.
SOURCE_SHA256 = {'examples/experiments/steering/mlp.py': '444ab1c60ceb2535193c80fd184545ac1affb4ab8ee912068a5b0b840ceefb19', 'examples/experiments/gpc/task_target_prior_peft_amp.py': '034391df7e52882f2892cf62b3a37b146155413fd38ede548d29c0c768a8ce06', 'protomotions/agents/amp/agent.py': 'b5869065d64ab0619fe27914567eb33a82f0cc2c1007ce705ddb62e998983d33', 'protomotions/agents/ppo/agent.py': 'ea82d85a7299f8db7ab27dd9c42bbb2e863ed86cea046a9825f051f7d5621bb1', 'protomotions/envs/base_env/reset/recovery.py': '67e419348359672a8d332ff39a9e86436be66f8a1063ddc2a29e61060785335a', 'protomotions/envs/control/target_control.py': 'a9515a0d1dae4ed2044fb25428c2ecd6f244705eb9e2370d857c4bc462b6942c', 'protomotions/envs/action/config.py': '480b481eae38654c07cb141e6acd842a4063486236323e6c815a66e9ec13b611', 'protomotions/envs/control/masked_mimic_tasks/goals.py': 'ee7ba67c04ab54e9cd10cf4d3d8a00fdf917e598d6a9f11f42e8a170a2734c66', 'protomotions/envs/control/command_source.py': '88109f4f79e18d8de4e8e8739a61244c5e06f39a25addc70ade61c47d385f2e2', 'protomotions/agents/amp/model.py': '8ccc58ede15e1365dad802981c4fce609620129f7dc00968623a0a2347673747'}


def verify_source(root):
    root = Path(root).resolve()
    for path, expected in SOURCE_SHA256.items():
        actual = hashlib.sha256((root / path).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"ProtoMotions source revision mismatch: {path}")
    return root


def train_command(root, *, robot, motion_file, name, simulator, num_envs,
                  batch_size, steps, config_only=False, scenes_file=None,
                  recipe="baseline", checkpoint=None, seed=0):
    root = verify_source(root)
    motion_file = Path(motion_file).resolve(strict=True)
    if not motion_file.is_file():
        raise ValueError("A locally authorized, retargeted motion corpus is required")
    if not robot.isidentifier() or not (root / "protomotions/robot_configs" / (robot+".py")).is_file():
        raise ValueError("Register the actual training body's RobotConfig first")
    if not name or not all(c.isalnum() or c in "-_" for c in name):
        raise ValueError("Invalid local experiment name")
    if min(num_envs, batch_size, steps) <= 0:
        raise ValueError("Positive training budget required")
    if recipe not in {"baseline", "host"}:
        raise ValueError("Unknown learning recipe")
    if recipe == "host" and (simulator != "mujoco" or num_envs != 1):
        raise ValueError("HoST adapter currently requires one MuJoCo environment")
    if checkpoint is not None:
        checkpoint = Path(checkpoint).resolve(strict=True)
    # Explicitly supplied body; never silently substitute G1/SMPL for AKARI.
    cmd = [sys.executable, "-m", "protomotions.train_agent",
           "--robot-name", robot, "--simulator", simulator,
           "--experiment-path", str(Path(__file__).with_name("protomotions_host.py" if recipe == "host" else "protomotions_amp.py").resolve()),
           "--motion-file", str(motion_file), "--experiment-name", name,
           "--num-envs", str(num_envs), "--batch-size", str(batch_size),
           "--training-max-steps", str(steps), "--headless", "true"]
    cmd += ["--seed", str(seed)]
    if checkpoint is not None:
        cmd += ["--checkpoint", str(checkpoint)]
    if scenes_file is not None:
        cmd += ["--scenes-file", str(Path(scenes_file).resolve(strict=True))]
    if config_only:
        cmd.append("--create-config-only")
    return cmd


def train(root, **kwargs):
    root = verify_source(root)
    cmd = train_command(root, **kwargs)
    env = os.environ.copy()
    env["WANDB_MODE"] = "disabled"
    env["PYTHONPATH"] = os.pathsep.join([str(root), str(Path(__file__).resolve().parents[1]),
                                        env.get("PYTHONPATH", "")])
    return subprocess.run(cmd, cwd=root, env=env, check=True)


# External Brain supplies a measured world-space destination, never joint commands.
# We subclass the source interface provided by ProtoMotions, not the controller.
from protomotions.envs.control.command_source import TargetCommandSourceConfig, TargetCommandSource
import torch


@dataclass
class BrainTargetConfig(TargetCommandSourceConfig):
    _target_: str = "nerva.protomotions_native.BrainTargetSource"


class BrainTargetSource(TargetCommandSource):
    def reset(self, env_ids, anchor_pos, anchor_rot):
        c = self.control
        c.tar_pos[env_ids] = anchor_pos
        c._update_target_heights(env_ids)
        c.tar_change_time[env_ids] = float("inf")

    def advance(self, state):
        # No autonomous task choice by NERVA; only Brain can change the goal.
        pass

    def set_goal(self, env_ids, xy):
        c = self.control
        ids = torch.as_tensor(env_ids, device=c.tar_pos.device)
        xy = torch.as_tensor(xy, device=c.tar_pos.device, dtype=c.tar_pos.dtype)
        if (ids.ndim != 1 or ids.dtype not in (torch.int32, torch.int64)
                or len(ids) == 0 or len(ids.unique()) != len(ids)
                or (ids < 0).any() or (ids >= len(c.tar_pos)).any()
                or xy.shape != (len(ids), 2) or not torch.isfinite(xy).all()):
            raise ValueError("Brain goal requires unique environment IDs and finite world XY")
        c.tar_pos[ids, :2] = xy
        c._update_target_heights(ids)
        c.tar_change_time[ids] = float("inf")


def apply_brain_target(env, env_ids, position_xy):
    source = env.control_manager.components["target"].command_source
    if not isinstance(source, BrainTargetSource):
        raise RuntimeError("NERVA is not running in explicit Brain-target inference mode")
    source.set_goal(env_ids, position_xy)


def pack_body_goals(*, body_names, conditionable_ids, anchor_id, frames,
                    style_frames, clock, goals, velocity=None, ground_height=None):
    """Native MaskedMimic goal contract (for a compatible trained policy only).
    Goal rows are Brain's measured world endpoint and deadline, not animation.
    This does not make AMP's planar target recipe a MaskedMimic policy.
    """
    from protomotions.envs.control.masked_mimic_tasks.goals import BodyGoal, pack_goals
    if clock.ndim != 1 or not torch.isfinite(clock).all():
        raise ValueError("Invalid simulator clock")
    if len(set(body_names)) != len(body_names):
        raise ValueError("Ambiguous body names")
    n=len(clock)
    def tensor(value):
        return torch.as_tensor(value, dtype=clock.dtype, device=clock.device)
    packed=[]
    for g in goals:
        if g["body"] not in body_names:
            raise ValueError("Unknown physical body")
        deadline=tensor(g["deadline"])
        if deadline.shape != clock.shape or (deadline < clock).any():
            raise ValueError("Deadline must be one non-expired time per environment")
        packed.append(BodyGoal(body_id=body_names.index(g["body"]), slot=g["slot"],
                               deadline=deadline, visible=torch.ones(n, dtype=torch.bool, device=clock.device),
                               position=tensor(g["position"]) if "position" in g else None,
                               rotation=tensor(g["rotation"]) if "rotation" in g else None))
    return pack_goals(packed,clock=clock,body_count=len(body_names),conditionable_ids=conditionable_ids,
                      anchor_id=anchor_id,frames=frames,style_frames=style_frames,
                      ground_height=ground_height,velocity=tensor(velocity) if velocity is not None else None,
                      velocity_mask=torch.ones((n,1), dtype=torch.bool, device=clock.device) if velocity is not None else None)


def main():
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--source", type=Path, required=True)
    p.add_argument("--robot", required=True)
    p.add_argument("--motions", type=Path, required=True)
    p.add_argument("--name", required=True)
    p.add_argument("--simulator", required=True)
    p.add_argument("--num-envs", type=int, required=True)
    p.add_argument("--batch-size", type=int, required=True)
    p.add_argument("--steps", type=int, required=True)
    p.add_argument("--scenes", type=Path)
    p.add_argument("--recipe", choices=["baseline","host"], default="baseline")
    p.add_argument("--checkpoint", type=Path)
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--train", action="store_true", help="Start actual learning; default only builds config")
    a=p.parse_args()
    if a.train and a.motions.stat().st_size == 0:
        p.error("Learning requires a nonempty, authorized motion corpus")
    train(a.source, robot=a.robot, motion_file=a.motions, name=a.name,
          simulator=a.simulator, num_envs=a.num_envs, batch_size=a.batch_size,
          steps=a.steps, config_only=not a.train, scenes_file=a.scenes,
          recipe=a.recipe, checkpoint=a.checkpoint, seed=a.seed)


if __name__ == "__main__":
    main()

