# AKARI OS: 3D physical rehearsal using the existing Brain and Ghost

This developmental mode is launched by the existing AKARI entry point.
It uses its real local Brain, IndependentGhost and Ghost SQLite with a
different, simulated physical body in place of Godot rendering. It does
not animate or replace the existing VRM room, and it cannot control hardware.

## Public components

- [Gymnasium Humanoid-v5](https://gymnasium.farama.org/environments/mujoco/humanoid/):
  existing 3D body, 17 actuators. Its compiled geometry provides actual body pose,
  contacts and obstacle rays. This experiment adds a board, speed-objective
  tracking, and contact-point slip measurement. No gait phase, reference
  pose sequence, or animation is used.
- [Stable-Baselines3 PPO](https://stable-baselines3.readthedocs.io/en/master/modules/ppo.html):
  optimize joint control from physical rollouts, with newly initialized weights.
- [Learning to walk in confined spaces using 3D representation](https://arxiv.org/abs/2403.00187):
  reference for separating external body-centered perception and physical motion
  from a high-level goal. The simple three beams here are not their representation.

## Local run

With the existing local Gemma 2/Ollama setup, install Gymnasium 1.2.3,
MuJoCo 3.3.7, Stable-Baselines3 2.7.1 and imageio 2.37.0 in a separate Python
environment, alongside the project's dependencies. No hardware transport.
Use a new private data directory, not the user's normal application state.

```sh
AKARI_BRAIN_BACKEND=ollama OLLAMA_NO_CLOUD=1 python run_akari_independent.py \
    --physics-training --cycles 2 --physics-stage clear --data-dir ./local-physics-trial
AKARI_BRAIN_BACKEND=ollama OLLAMA_NO_CLOUD=1 python run_akari_independent.py \
    --physics-training --cycles 2 --physics-stage obstacle --data-dir ./local-physics-trial
```

The Brain can specify a purpose and a bounded forward velocity, zero for
stillness, or no measurable endpoint. A different goal is not substituted.
NERVA owns PPO and measurements; replaying the same purpose is not learning
evidence. It trains at most one bounded batch per accepted goal. Use
`--freeze-motor` to attempt a fresh Brain-selected goal without parameter
updates. A verified result remains in the same Ghost DB and is available
to the next Brain decision, even after restart; it is never a replay command.

This is not a finished motor system. Early falls, board contact, unachieved
targets, and measured contact slip are separate results. Thresholds in
the experiment are diagnostic, not the LOCK acceptance criteria.
No live Godot naturalness, general navigation, object recognition, or
real-robot safety claim. The user-facing branch contains code only.
