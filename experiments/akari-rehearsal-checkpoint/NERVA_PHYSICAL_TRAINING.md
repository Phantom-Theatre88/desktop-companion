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

## Ground reaction measurements

The live screen displays solver ground-on-foot vectors in world coordinates.
They are not foot pressure, torques, or a separate policy input.

An optional `--physics-load-study` adds a training cost for per-foot upward
ground reaction above 1.5 simulated bodyweights, inspired by the G1
excess-force reward. Use a separate trial directory for this comparison.
The threshold is diagnostic and not an approved safety limit; lower force
alone is not better locomotion. The default still measures force without
that additional reward.

## Live training on macOS

```sh
AKARI_BRAIN_BACKEND=ollama OLLAMA_NO_CLOUD=1 mjpython run_akari_independent.py \
    --physics-training --physics-live --physics-stage clear --physics-steps 65536 \
    --cycles 1 --data-dir ./local-physics-trial
```

The window displays the first environment actually producing PPO training data.
It is not the saved-model inspection above. When a rollout is optimized, the
next rollout displays the changed policy hash and update count. The complete
receipt records hashes before and after the batch. Eight unseen initial
conditions with unseen floor friction are evaluated without training or
assistance. The active viewer closes after this bounded live training batch.
Closing the viewer requests that the active batch stop after the current tick.

Optional `--physics-support-curriculum` follows the fading-assistance idea
from [Yu, Turk and Liu](https://faculty.cc.gatech.edu/~turk/paper_pages/2018_symmetric_locomotion/).
It applies no forward force and does not drive joint positions or dictate gait
timing. It only reduces balance support after training rollouts meet the
survival thresholds; a bounded run may finish without reaching zero.
the value displayed is a percentage of the harness setting, not a percentage
of bodyweight. Evaluation is always unassisted. Support may fail to improve
behavior: measure completion, falls and contact slip, not just update count.

## Trial and error across Brain, Ghost and NERVA

Brain reconsiders a verified, comparable prior failure and generates a
hypothesis and a next observation that could help test it. The hypothesis
does not override measured facts or issue joint commands. Ghost stores
facts separately from prior affect and hypotheses and recalls experience
only for the same simulated body and a comparable observed situation.
The resulting context-specific watchfulness is not a command to move
or wait or a permanent mood change. Unknown and interrupted results
are never used as evidence of success or failure.

NERVA trains a candidate, compares it with the incumbent on matched
previously unseen starts without external support, and only changes the
active checkpoint when the promotion criteria justify it. An improvement
in speed alone cannot excuse worse falls, contacts or sliding. A rejected
candidate may change weights without changing AKARI's active controller.
The matched held-out starts are a promotion test, not a final proof of
transfer to the production body or to all environments.

## Step 0.1: natural, useful and efficient experience

[Christiano et al.](https://arxiv.org/abs/1706.03741) learn a neural reward
from comparisons of measured behavior segments, then use that reward to
train a policy. The local implementation adopts that separation: naturalness
is learned from independently reviewed pairs and enters motor training before
an efficiency bonus is available. There is no motion or route lookup.
Task success, naturalness and physical work are recorded separately.
Unknown naturalness cannot be counted as approval, and synthetic comparisons
cannot enable rewards in a real AKARI session.

The local trainer can consume a data-only JSON corpus with version
`mujoco-humanoid-local-43/v1` through `--step01-natural-corpus` in live mode.
It requires disjoint training and held-out scenes, review provenance, equal
window lengths and a reviewed reference at the boundary for naturalness.
The schema is tied to the physics body: root height, torso up vector,
linear velocity, 17 joint positions, 17 joint velocities, and 2 ground-contact
flags. A stock mocap clip or an approving text comment is not a compatible
measurement. Poor held-out preferences block this mode. This is not proof of
natural movement in Godot or any other rig.

The motion-policy training state persists even when it fails comparison
with the active policy. Brain's own trials compare its hypotheses against
physical outcomes, while Ghost consumes the attention implications of
related experiences, without running motor decisions. These links do not by
themselves establish active natural behavior across all three roles.
