# NERVA: HoST transfer experiment 2026-12-24

Status: experimental in NERVA native training path, NOT adopted as production or proven standing recovery.

## Notion six-point evaluation
1. Improve recovery from diverse fallen poses, smooth joint control, energy efficiency.
2. [HoST official implementation](https://github.com/OpenRobotLab/HoST), [paper](https://arxiv.org/abs/2502.08378), source inspected: `legged_gym/legged_gym/envs/base/host_ground.py`: `_reward_head_height`, `_reward_orientation`, `_reward_action_rate`, `_reward_smoothness`, `update_force_curriculum`, `step`. SHA256 ffa9e0c9a1ed96d505274ea3456d4990ead92e019f8e32bd0756e849b9cfb5cc. G1 config SHA256 11c41a7ccb784ca6883124f1487462b364d28d996352c34ec2aefe92f31b907d. No G1 pretrained weights or dataset reused.
3. HoST MIT; license notice included. No third-party model/data licensing assertion. ProtoMotions pinned ad3be4df7d0841c30d2cb1e26d2a60262ce43b6d; identical local crouch example motion both variants, SHA256 2532970f835442afd44c0d5e24d948deac6d6261d78416d41719a9f22a7a5236; not a human motion corpus.
4. `nerva/protomotions_native.py --recipe host --checkpoint ... --seed 0`, `protomotions_host.py`, `host_curriculum.py`; maintains AMP/PPO, full joint policy and Brain goal interface. No hand-authored stand-up trajectory. No Ghost/Brain changes. CPU single MuJoCo adapter, simulation only.
5. B: adapted algorithms to morphologically normalized SOMA23, not direct G1 robot copy. Gaussian head clearance, gated upright reward, joint command regularization, success-gated root assistance. Multi-critic, terrain curriculum, force/action scale joint schedule not ported. HumanUP source inspected (`g1waist_up.py` SHA256 4655d5694cb68787d65e496ffd97b6e71869b77cc9bc8531db8c4ae1fa5c0c74; Apache-2.0), discovery then tracking and dynamic regularization not ported yet. 
6. Same 512-step warm-start; both add 4096 steps (128 epochs, seed 0); baseline initial attempt interrupted by RAM, discarded, rerun from identical checkpoint. All evals via BaseEnv, no assistance, seeds 31/47/99/132, matched saved initial state, 255 steps each, 66 axes. No standing success, no demonstrated human naturalness. Success requires hip >= .8 nominal hip, head clearance >= 1.15 nominal hip, root upright >= .8, both feet touching ground, root speed <= .35 m/s for >= 1 s. 

| Mean of four trials | Initial 512-step policy | Baseline +4096 | HoST +4096 |
|--|--:|--:|--:|
| Standing success | 0/4 | 0/4 | 0/4 |
| Max hip height m | 0.5206 | 0.5561 | 0.5148 |
| Max head clearance m | 0.5253 | 0.5829 | 0.3635 |
| Final goal distance m | 1.0845 | 1.1744 | 1.0959 |
| Action rate RMS | 0.0837 | 0.0416 | 0.0341 |
| Est. absolute joint work J | 15487.17 | 9116.87 | 6985.04 |

Action rate decreased 18.07% and estimated mechanical work 23.38% vs equal-budget baseline, but maximum head clearance decreased 37.65%, max hip decreased 7.43%. Work proxy is not electrical consumption or task efficiency because task failed. Assistance remained .6 body weight (3976 force-applied steps; 14 terminal episodes); no criterion reached. No causal attribution to a particular reward as experiment bundles changes. One training seed and four evaluation poses, no significance claim, no formal AKARI verification. Inference assistance explicitly disabled post-training in saved source. Unit checks passed for tolerance, height, decay threshold/clamp, native launcher.
 
Next: do NOT merely increase training count or create joint motion sequences. Isolate the reward vs physical curriculum components; analyze competing crouch AMP and task objectives, evaluate recovery-specific multi-critic (HoST) or discovery-then-tracking (HumanUP) with progress-based regularization, then compare identical budgets and zero external force. Keep baseline default. Human naturalness must be separately tested with adequate licensed motion references and visual evaluation.
