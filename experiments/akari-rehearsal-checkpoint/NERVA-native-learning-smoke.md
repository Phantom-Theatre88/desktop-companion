# NERVA native learning smoke test — 2026-12-24
Status: native AMP/PPO actual learning and paired fall rollout completed; capability and final adoption NOT accepted.
- Source: https://github.com/NVlabs/ProtoMotions/tree/ad3be4df7d0841c30d2cb1e26d2a60262ce43b6d (Apache-2.0 code). Use exact original source, apply `nerva/protomotions_cpu_single.patch` from its root with `patch -p1`. This modifies only CPU launcher and checkpoint collectives, not PPO/AMP update or reward.
- Motion: official packaged crouch_soma23.pt (SHA256 2532970f835442afd44c0d5e24d948deac6d6261d78416d41719a9f22a7a5236). Official training example: https://github.com/NVlabs/ProtoMotions/blob/ad3be4df7d0841c30d2cb1e26d2a60262ce43b6d/docs/source/user_guide/gpc.rst . For local research test; data separate terms, no public redistribution or production license assertion. This is one limited style reference, not a comprehensive human-motion corpus.
- Body: SOMA23 surrogate (23 body links, 66 controlled joint axes; no independent fingers, face). Not final AKARI rig.
- CPU single env: Python 3.12, Torch 2.7.1+cpu, MuJoCo 3.5.0, dm-control 1.0.37, tensordict 0.9.0, Lightning 2.6.6, protobuf 6.33.6. Set TORCHDYNAMO_DISABLE=1 for quick testing and WANDB_MODE=disabled. GPU selection remains independent of production hardware.
- Recipe: native AMP discriminator batch capped by actual minibatch; no hand-authored movement. Original target reward, full-body state, fall recovery bank, self collision. Train command from source root with adapter on PYTHONPATH:
```sh
python -m nerva.protomotions_native --source "$PWD" --robot soma23 --motions /absolute/path/crouch_soma23.pt --name nerva_soma23_cpu_train --simulator mujoco --num-envs 1 --batch-size 32 --steps 512 --train
```
Preserve the initial last.ckpt before first overwrite as before.ckpt. The successful run saved epoch=0, step_count=0 and epoch=16, step_count=512. All 3 actor weight matrices, 3 discriminator, 6 critic matrices changed. Actor first matrix L2 delta 0.170887; discriminator first matrix 1.414008.
```sh
python -m nerva.protomotions_compare --before results/nerva_soma23_cpu_train/before.ckpt --after results/nerva_soma23_cpu_train/last.ckpt --out ./paired --seed 31 --steps 300
python -m nerva.protomotions_render_measured --trace ./paired/measured_rollouts.npz --out ./paired/comparison.mp4
```
Same cached fall snapshot, Brain XY target 1m away, seed31. Both 255 steps (~8.5s), both terminated. Root height initial 0.142336m both, maxima 0.365136 vs 0.396816m, final 0.050731 vs 0.073660m. Final distance 0.490135 vs 0.491790m; closest 0.291459 vs 0.469085m. 66/66 varying action dimensions both. No performance improvement demonstrated; no standing, naturalness not satisfied. Brain XY source exercised via explicit adapter in harness, actual Brain integration still pending. Official training recipe benefits must be verified over multiple unseen goals, independent fall conditions and richer licensed style data with equivalent body/reward baseline. No physical hardware.
- Before checkpoint SHA256 1869bf8200803e99ceab5583282dc0313a48d43d9af744b2e5e49de02c10d230
- After checkpoint SHA256 5553dbe8173079be3c7fe164479511f034d525bc95ef613c36ba8ac24c4fb9a3
