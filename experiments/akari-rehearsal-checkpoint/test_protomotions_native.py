"""Integration tests against the actual pinned upstream implementation.
No motion corpus or private rig required. These are network/config contracts,
not learned-quality tests or an AKARI physical demonstration.
"""
import unittest
from pathlib import Path
from types import SimpleNamespace
import os
import tempfile

import torch
from tensordict import TensorDict
from protomotions.agents.amp.model import AMPModel
from protomotions.robot_configs.factory import robot_config
from nerva import protomotions_amp as recipe
from nerva.protomotions_native import BrainTargetSource, BrainTargetConfig, apply_brain_target, verify_source, train_command, pack_body_goals


class NativeNervaTest(unittest.TestCase):
    def test_full_body_network_and_pd(self):
        torch.manual_seed(17)
        torch.set_num_threads(1)
        args = SimpleNamespace(batch_size=32, training_max_steps=64, scenes_file=None)
        for body, expected in (("anatomic_soma", 52), ("soma23", 66)):
            with self.subTest(body=body):
                r = robot_config(body)
                e = recipe.env_config(r, args)
                c = recipe.agent_config(r, e, args)
                self.assertEqual(c._target_, "protomotions.agents.amp.agent.AMP")
                self.assertEqual(r.number_of_actions, expected)
                self.assertEqual(c.model.actor.num_out, expected)
                self.assertEqual(e.recovery_reset.recovery_prob, 0.25)
                self.assertFalse(e.control_components["target"].enable_fall_termination)
                self.assertFalse(e.control_components["target"].enable_gap_termination)
                self.assertFalse(e.control_components["target"].enable_stuck_termination)
                self.assertNotIn("mimic_target_poses", c.model.in_keys)
                net = AMPModel(c.model)
                # Real AMP network on dimensionally appropriate synthetic tensors.
                # Inputs below are fixtures, not an actual character's sensor readings.
                b = r.kinematic_info.num_bodies
                observations = TensorDict({
                    "max_coords_obs": torch.randn(2, b*15),
                    "historical_max_coords_obs": torch.randn(2, b*15*8),
                    "task_obs": torch.randn(2, 2),
                    "nearest_surface": torch.randn(2, len(r.trackable_bodies_subset)*3),
                }, batch_size=[2])
                ans = net(observations)
                for k in ("action", "value", "disc_logits", "disc_value"):
                    self.assertTrue(torch.isfinite(ans[k]).all(), k)
                self.assertEqual(ans["action"].shape, (2, expected))
                pd = e.action_config.apply(ans["action"])
                self.assertEqual(pd["processed_action"].shape, (2, expected))
                self.assertTrue(torch.isfinite(pd["processed_action"]).all())
                # Verify neural weights can update on the upstream network;
                # this synthetic gradient is not a PPO training rollout.
                loss = ans["mean_action"].square().mean() + ans["value"].square().mean()
                opt = torch.optim.Adam(net.parameters(), lr=1e-4)
                opt.zero_grad(); loss.backward()
                changed = [(p, p.detach().clone()) for p in net.parameters() if p.grad is not None and p.grad.abs().sum()>0]
                self.assertTrue(changed)
                opt.step()
                self.assertTrue(any(not torch.equal(p, before) for p,before in changed))
                print(body, "actual AMP actor/discriminator/critic + PD", expected,
                      "actions; finite; gradient path confirmed", flush=True)

    def test_brain_target(self):
        c = SimpleNamespace(tar_pos=torch.zeros(2,3),tar_change_time=torch.zeros(2))
        def heights(ids): c.tar_pos[ids,2]=0.1
        c._update_target_heights=heights
        src=BrainTargetSource(BrainTargetConfig(), c)
        src.reset(torch.tensor([0,1]),torch.tensor([[1.,2.,0.4],[3.,4.,0.5]]),None)
        env=SimpleNamespace(control_manager=SimpleNamespace(components={"target":SimpleNamespace(command_source=src)}))
        apply_brain_target(env,[0],[[2.,-1.]])
        torch.testing.assert_close(c.tar_pos[:,:2],torch.tensor([[2.,-1.],[3.,4.]]))
        src.advance(None)
        torch.testing.assert_close(c.tar_pos[:,:2],torch.tensor([[2.,-1.],[3.,4.]]))
        with self.assertRaises(ValueError): apply_brain_target(env,[0],[[float("nan"),0.]])
        with self.assertRaises(ValueError): apply_brain_target(env,[0,0],[[1.,2.],[3.,4.]])
        with self.assertRaises(ValueError): apply_brain_target(env,[2],[[1.,2.]])
        self.assertTrue(torch.isinf(c.tar_change_time).all())

    def test_sparse_goals(self):
        r=robot_config("anatomic_soma")
        body_names=list(r.kinematic_info.body_names)
        ids=list(r.body_indices(*r.trackable_bodies_subset))
        anchor=r.anchor_body_index
        clock=torch.tensor([2.])
        body="LeftHand"
        result=pack_body_goals(body_names=body_names,conditionable_ids=ids,anchor_id=anchor,
            frames=5,style_frames=0,clock=clock,goals=[
                {"body":body,"slot":0,"deadline":[3.],"position":[[0.3,0.2,0.9]]},
                {"body":"RightFoot","slot":0,"deadline":[3.],"position":[[0.1,-0.4,0.1]]}])
        torch.testing.assert_close(result.ref_pos[0,0,body_names.index(body)],torch.tensor([0.3,0.2,0.9]))
        self.assertEqual(int(result.target_bodies_masks.sum()),2)
        self.assertFalse(result.style_frame_masks.any())
        self.assertFalse(result.velocity_command_mask.any())

    def test_pinned_upstream_command(self):
        root=verify_source(os.environ["NERVA_PROTO_ROOT"])
        with tempfile.TemporaryDirectory() as tmp:
            motion=Path(tmp)/"fixture.pt";motion.touch()
            cmd=train_command(root,robot="anatomic_soma",motion_file=motion,name="akari_contract",
                              simulator="mujoco",num_envs=1,batch_size=32,steps=32,config_only=True)
            self.assertIn("protomotions.train_agent",cmd)
            self.assertNotIn("--use-wandb",cmd)
            self.assertIn("--create-config-only",cmd)
            with self.assertRaises(ValueError):
                train_command(root,robot="unknown",motion_file=motion,name="akari_contract",
                              simulator="mujoco",num_envs=1,batch_size=32,steps=32)

if __name__=="__main__":
    unittest.main(verbosity=2)
