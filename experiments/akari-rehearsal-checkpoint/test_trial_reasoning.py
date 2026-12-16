import sqlite3
import tempfile
import unittest
from pathlib import Path
from nerva.trial_reasoning import HypothesisBook, parse_plan, design_trial, PLAN_GRAMMAR
from nerva.ollama_local import schema_for

recipe={"hypotheses":["Early support is lost.","Speed changes the chance of failure."],
        "tests":[{"velocity_x":.31,"metric":"terminated_early_fraction","predictions":[.95,.2],"why":"See if falls change."},
                 {"velocity_x":.13,"metric":"terminated_early_fraction","predictions":[.9,.35],"why":"Compare falls at a different goal."}]}
def attempt(terminal):
    return {"policy_trial_schema":1,"goal_velocity_x":.31,"state":"goal_not_met",
            "held_out_seeds":[1,2,3,4],"candidate_weight_sha256":"new",
            "after":{"terminated_early":0,"median_sim_time_s":5.4,"median_slip_m":.01,"median_velocity_m_s":.3},
            "candidate_after":{"terminated_early":terminal,"median_sim_time_s":1.4,
                "median_slip_m":.06,"median_velocity_m_s":.2,"goal_met":False}}

class ActiveTrialTest(unittest.TestCase):
    def test_predictions_are_refuted_by_the_measured_candidate_not_release(self):
        with tempfile.TemporaryDirectory() as d:
            path=Path(d)/"memory.db"
            with sqlite3.connect(path) as db:
                b=HypothesisBook(db)
                plan=parse_plan(recipe,[],.20,{})
                self.assertEqual(plan["velocity_x"],.31)
                lesson=b.settle("take-1","body:room",plan,attempt(4))
                self.assertEqual(lesson["observed"]["terminated_early_fraction"],1)
                self.assertAlmostEqual(lesson["prediction_errors"][recipe["hypotheses"][0]],.05)
                self.assertAlmostEqual(lesson["prediction_errors"][recipe["hypotheses"][1]],.8)
                self.assertEqual(lesson["control_version"],"new")
                self.assertIsNone(b.settle("take-2","body:room",plan,dict(attempt(1),viewer_closed=True)))
            with sqlite3.connect(path) as db:
                b=HypothesisBook(db)
                self.assertEqual(len(b.experience("body:room")),1)
                self.assertEqual(b.attention("body:other"),{})
                self.assertEqual(b.attention("body:room")["terminated_early_fraction"]["trials"],1)
                self.assertEqual(parse_plan(recipe,b.experience("body:room"),.20,b.attention("body:room"))["velocity_x"],.13)
    def test_model_has_to_generate_two_different_trials(self):
        duplicate={**recipe,"tests":[recipe["tests"][0]]*2}
        with self.assertRaises(ValueError): parse_plan(duplicate,[],.2,{})
        with self.assertRaises(ValueError): parse_plan(recipe,[],.31,{})
        self.assertEqual(schema_for(PLAN_GRAMMAR)["required"],["hypotheses","tests"])

    def test_rejected_ppo_checkpoint_still_seeds_next_training_batch(self):
        # Synthetic-only unit test of real optimizer serialization. No physics.
        from unittest.mock import patch
        import gymnasium as gym
        import numpy as np
        from gymnasium.spaces import Box
        from nerva.physics_training import PhysicalNerva
        class ScalarEnvironment(gym.Env):
            action_space=Box(-1.,1.,shape=(1,),dtype=np.float32)
            observation_space=Box(-10.,10.,shape=(2,),dtype=np.float32)
            def __init__(self,*args,**kwargs):pass
            def reset(self,*,seed=None,options=None):
                super().reset(seed=seed)
                self.i=0
                return np.zeros(2,dtype=np.float32),{}
            def step(self,action):
                self.i+=1
                return np.array([action[0],self.i/20],dtype=np.float32),float(-abs(action[0]-.14)),self.i==20,False,{}
        measurements={"terminated_early":8,"wall_contacts":0,"median_slip_m":.07,
                      "median_forward_m":.25,"median_sim_time_s":1.,"median_velocity_m_s":.25,"goal_met":False}
        with tempfile.TemporaryDirectory() as d,patch("nerva.physics_environment.Body",ScalarEnvironment),patch.object(PhysicalNerva,"measure",return_value=measurements):
            path=Path(d)/"training"
            first=PhysicalNerva(path,steps=2048).attempt(.24,learn=True)
            second=PhysicalNerva(path,steps=2048).attempt(.24,learn=True)
            self.assertTrue(first["weights_updated"])
            self.assertEqual(first["policy_promotion"],"no_verified_improvement")
            self.assertFalse((path/"ACTIVE").exists())
            self.assertTrue(second["learning_resumed"])
            self.assertEqual(second["weight_sha256_before"],first["carry_forward_weight_sha256"])
            self.assertEqual(second["transitions_from"],first["transitions_to"])
            self.assertEqual(second["active_weight_sha256"],first["active_weight_sha256"])
