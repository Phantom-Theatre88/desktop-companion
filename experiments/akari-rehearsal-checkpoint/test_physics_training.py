import json
from pathlib import Path
import tempfile
import unittest
from nerva.physics_training import brain_goal, run, PhysicalNerva
from run_akari_independent import IndependentGhost

class StubBrain:
    goals=[]
    packets=[]
    def __init__(self, _log):pass
    def __enter__(self):return self
    def __exit__(self,*exc):pass
    def request(self,_path,payload,timeout):
        self.packets.append(payload["prompt"])
        return {"content":json.dumps(self.goals.pop(0))}

class Body:
    attempts=[]
    def __init__(self,path,*,stage,load_study):pass
    def observe(self):return {"forward_distance_samples_m":[.8,.9,1.1]}
    def attempt(self,velocity,*,learn):
        self.attempts.append((velocity,learn))
        return {"attempted":True,"state":"goal_not_met","goal_velocity_x":velocity,
                "after":{"median_forward_m":.071,"wall_contacts":0}}

class PhysicsIntegration(unittest.TestCase):
    def test_same_ghost_remembers_verified_receipt_but_does_not_replay_command(self):
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            StubBrain.goals=[{"purpose":"Observe the unfamiliar space by moving slowly.","velocity_x":.31},
                             {"purpose":"I am still considering.","velocity_x":None}]
            StubBrain.packets.clear();Body.attempts.clear()
            first=run(path,1,brain_factory=StubBrain,learner_factory=Body)[0]
            self.assertEqual(Body.attempts,[(.31,True)])
            g=IndependentGhost(path/"ghost.sqlite3")
            try:
                data=g.memory.db.execute("SELECT data FROM nerva_physical_experience").fetchone()[0]
                self.assertEqual(json.loads(data),first)
                self.assertIsNotNone(g.memory.db.execute("SELECT 1 FROM accepted WHERE event_id=?",(first["id"],)).fetchone())
            finally:g.memory.close()
            second=run(path,1,brain_factory=StubBrain,learner_factory=Body)[0]
            self.assertIn(first["id"],StubBrain.packets[-1])
            self.assertIn("0.071",StubBrain.packets[-1])
            self.assertFalse(second["evidence"]["attempted"])
            self.assertEqual(Body.attempts,[(.31,True)])

    def test_limits_refuse_instead_of_clamping_a_goal(self):
        StubBrain.goals=[{"purpose":"go much faster","velocity_x":4}]
        with self.assertRaises(ValueError):
            brain_goal(StubBrain(None),{}, {}, None)


    def test_actual_mujoco_sensor_separates_clear_and_blocked_scene(self):
        import importlib.util
        if importlib.util.find_spec("mujoco") is None:
            self.skipTest("needs local 3D physics runtime")
        with tempfile.TemporaryDirectory() as temp:
            clear=PhysicalNerva(Path(temp)/"clear",stage="clear").observe()
            obstacle=PhysicalNerva(Path(temp)/"obstacle",stage="obstacle").observe()
            self.assertEqual(clear["forward_distance_samples_m"],[3.,3.,3.])
            self.assertLess(min(obstacle["forward_distance_samples_m"]),1.5)


    def test_floor_force_points_up_and_matches_known_weight(self):
        import importlib.util
        if importlib.util.find_spec("mujoco") is None:
            self.skipTest("needs local 3D physics runtime")
        import mujoco
        from nerva.physics_environment import Body, excessive_load_cost, upward_floor_reaction
        body=Body.__new__(Body)
        body.m=mujoco.MjModel.from_xml_string("""
        <mujoco><worldbody><geom name="floor" type="plane" size="2 2 .01"/>
        <body pos="0 0 .3"><freejoint/><geom name="left_foot" type="sphere"
          size=".06" mass="2"/></body></worldbody></mujoco>""")
        body.d=mujoco.MjData(body.m)
        body.floor=body.m.geom("floor").id
        body.feet=[body.m.geom("left_foot").id,-1]
        self.assertEqual(body.floor_reactions(),[])
        for _ in range(900):mujoco.mj_step(body.m,body.d)
        force=upward_floor_reaction(body.floor_reactions())
        self.assertAlmostEqual(force["left"],19.62,places=1)
        self.assertEqual(force["right"],0.)
        self.assertEqual(excessive_load_cost(force,19.62),0.)
        self.assertAlmostEqual(excessive_load_cost({"left":39.24,"right":0.},19.62),.5)


    def test_balance_harness_is_training_only_and_never_pushes_forward(self):
        import importlib.util
        if importlib.util.find_spec("mujoco") is None:
            self.skipTest("needs local 3D physics runtime")
        import numpy as np
        from nerva.physics_environment import Body, make_asset
        with tempfile.TemporaryDirectory() as temp:
            path=Path(temp)
            make_asset(path)
            training=Body(path,.2,training=True,motor_curriculum=True)
            evaluation=Body(path,.2,motor_curriculum=True)
            try:
                evaluation.reset(seed=44)
                with self.assertRaises(ValueError):
                    evaluation.set_balance_assist(.5)
                training.reset(seed=41)
                training.d.qvel[1]=.5
                training.d.qvel[2]=-.6
                training.set_balance_assist(.7)
                original_step=training.env.step
                capture=[]
                def read_wrench(action):
                    capture.append(training.d.xfrc_applied[training.torso].copy())
                    return original_step(action)
                training.env.step=read_wrench
                training.step(np.zeros(training.action_space.shape))
                self.assertEqual(capture[0][0],0.)
                self.assertLess(capture[0][1],0.)
                self.assertGreater(capture[0][2],0.)
                self.assertFalse(training.d.xfrc_applied.any())
                training.set_balance_assist(0.)
                training.step(np.zeros(training.action_space.shape))
                self.assertFalse(capture[1].any())
            finally:
                training.close()
                evaluation.close()
