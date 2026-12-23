# NERVA native learning — development integration (2026-12-24)

**Not a replacement of the accepted production policy; no physical hardware.**
Implementation uses ProtoMotions 3.1.0 at commit
`ad3be4df7d0841c30d2cb1e26d2a60262ce43b6d` (Apache-2.0 source;
https://github.com/NVlabs/ProtoMotions). Keep all upstream copyright/license
notices. Use only locally authorized motion data and body assets; dataset and
model licenses are separate. No upstream checkpoints or datasets copied here.

- `nerva/protomotions_amp.py` composes the actual upstream AMP/PPO agent
  (actor, task critic, style discriminator, style critic), target observations,
  target reward, full-body PD action transform and simulated settled fall reset.
  The actor width comes from the registered body, not fixed 14/17/23/29 axes.
  Initially 25% of resets are sampled from the upstream fall-pose bank
  (an experimental parameter, not a LOCK). No automatic early termination for
  target-control fall/gap/stuck; self collision enabled. Training targets are
  sampled by the upstream target source; no scripted motor trajectories.
- `nerva/protomotions_native.py` launches the upstream trainer with explicit
  body/config, local corpus and budget (no W&B logging); checks pinned source
  file hashes. No automatic substitution of a foreign body or weight file.
  Native target inference accepts Brain's explicit observed XY target through
  the upstream TargetCommandSource extension. The current Brain entry point
  only supplies velocity_x, so it is NOT silently redirected to target control.
  The separate sparse named-body goal input calls the upstream MaskedMimic
  packer for a future compatible policy; the AMP recipe currently consumes XY
  targets, not arbitrary multi-body goals. It does not choose an intention.
- `test_protomotions_native.py`: actual upstream AMP network/PD action transform
  on 52- and 66-DOF reference-body configurations, synthetic tensor inputs,
  differentiability and weight change, explicit target-source checks, native
  sparse goal masks, pinned launch command. The upstream CLI was also executed
  using --create-config-only and an empty test fixture (not training data);
  context bindings validated and resolved configs saved. Four tests passed.
  No learned movement performance, safety qualification or real training
  improvement is established.

## Local installation and launch

Use the pinned source checkout and its installation instructions for the chosen
simulator; the source is not bundled. Start from this experiment's directory
with the checkout on PYTHONPATH. The command below creates a config only by
default. The example body is a research fixture, not the AKARI character.
Register a compatible AKARI RobotConfig as its physical specification matures;
this is not a prerequisite for developing the upstream learning integration.

```sh
export PYTHONPATH="/path/to/ProtoMotions:$PWD"
python -m nerva.protomotions_native --source /path/to/ProtoMotions \
  --robot anatomic_soma --motions /path/to/authorized-retargeted.pt \
  --name nerva_native_dev --simulator mujoco --num-envs 1 --batch-size 32 --steps 32
NERVA_PROTO_ROOT=/path/to/ProtoMotions python test_protomotions_native.py
```

For actual training, add `--train` and choose the compute backend and rollout
budget for that body. Use an authorized motion library retargeted to that
body. The BONES-SEED full dataset has its own agreement; do not infer permission
from the source license. The currently tested empty fixture is deliberately not
usable as motion data. No model from this integration has been promoted.
For actual inference external Brain calls `apply_brain_target(env, ids, xy)`
after loading a compatible native policy with the recipe's inference overrides.
Future integration must return measured results to existing Brain/Ghost,
honor independent safety checks, and evaluate naturalness with human evidence.
Do not equate discriminator reward, a single target or a weight change with
AKARI learning generalized natural body control. Compare initial vs. learned
policy under common held-out physical conditions, including fall recovery,
target error, safe contacts, joint limits and independent naturalness review.
