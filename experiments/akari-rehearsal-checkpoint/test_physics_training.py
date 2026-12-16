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
    def __init__(self,path,*,stage):pass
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
