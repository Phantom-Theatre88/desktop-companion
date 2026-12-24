"""NERVA native whole-body AMP/PPO recipe, not an animation controller.

Uses NVIDIA ProtoMotions public implementation (Apache-2.0), pinned in
protomotions_native.py. No copied weights, no motion playback at inference.
Adapted configuration composition, not a reimplementation of AMP or PPO.
"""
from dataclasses import replace

from examples.experiments.steering import mlp as amp
from examples.experiments.gpc import task_target_prior_peft_amp as target
from protomotions.envs.base_env.config import RecoveryResetConfig
from protomotions.envs.motion_manager.config import MotionManagerConfig
from protomotions.agents.evaluators.config import EvaluatorConfig

terrain_config = amp.terrain_config
scene_lib_config = amp.scene_lib_config
motion_lib_config = amp.motion_lib_config


def configure_robot_and_simulator(robot_cfg, simulator_cfg, args):
    # Keep asset-specific gains/limits, do not import another body's PD constants.
    robot_cfg.asset.self_collisions = True


def env_config(robot_cfg, args):
    # Direct upstream target-control/reward, full-body sensors and physical action map.
    env = target.env_config(robot_cfg, args)
    # Use regular AMP reference-pose sampling instead of tracking/playback.
    env.motion_manager = MotionManagerConfig(init_start_prob=0.2)
    # Upstream recovery bank constructs physically settled fall poses.
    env.recovery_reset = RecoveryResetConfig(recovery_prob=0.25, fall_sim_steps=150)
    # Match the genuine AMP recipe's reference history; no trajectory target inputs.
    env.observation_components["historical_max_coords_obs"] = amp.env_config(
        robot_cfg, args
    ).observation_components["historical_max_coords_obs"]
    return env


def agent_config(robot_cfg, env_cfg, args):
    base = amp.agent_config(robot_cfg, env_cfg, args)
    model = base.model
    keys = ["max_coords_obs", "task_obs", "historical_max_coords_obs", "nearest_surface"]
    # dataclasses.replace recomputes the model's declared observation union.
    actor = replace(model.actor, in_keys=keys, num_out=robot_cfg.number_of_actions,
                    mu_model=replace(model.actor.mu_model, in_keys=keys,
                                     num_out=robot_cfg.number_of_actions))
    critic = replace(model.critic, in_keys=keys)
    cfg = replace(base, model=replace(model, actor=actor, critic=critic),
                  evaluator=EvaluatorConfig(score_key=None),
                  amp_parameters=replace(base.amp_parameters,
                      discriminator_batch_size=min(base.amp_parameters.discriminator_batch_size, args.batch_size)))
    # Keep upstream discriminator and separate critic, optimization, reward mixture.
    # No success label is issued until paired external evaluations have been performed.
    return cfg


def apply_inference_overrides(configs, args):
    from nerva.protomotions_native import BrainTargetConfig
    configs.env.control_components["target"].command_source = BrainTargetConfig()
    configs.env.recovery_reset.recovery_prob = 0.0

