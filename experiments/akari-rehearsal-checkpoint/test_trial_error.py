import json
from nerva.ollama_local import schema_for
from nerva.trial_error import REFLECTION_GRAMMAR
import sqlite3
import unittest
from nerva.trial_error import TrialMemory, decide_promotion, reconsider

def metrics(**kw):
    return dict({"terminated_early":4,"wall_contacts":0,"median_slip_m":.04,
                 "median_forward_m":.5,"median_sim_time_s":2.,
                 "median_velocity_m_s":.25,"goal_met":False},**kw)

class TrialError(unittest.TestCase):
    def test_local_ollama_accepts_reflection_contract(self):
        self.assertEqual(schema_for(REFLECTION_GRAMMAR)['required'],['hypothesis','evidence_key','test'])

    def test_bad_or_equal_model_never_replaces_policy(self):
        before=metrics()
        self.assertEqual(decide_promotion(before,metrics(terminated_early=5),.25),"safety_regression")
        self.assertEqual(decide_promotion(before,metrics(terminated_early=3,median_slip_m=.08),.25),"slip_regression")
        self.assertEqual(decide_promotion(before,before,.25),"no_verified_improvement")
        self.assertEqual(decide_promotion(before,metrics(terminated_early=3),.25),"adopted")
        self.assertEqual(decide_promotion(before,metrics(terminated_early=3),.25,interrupted=True),"interrupted")

    def test_remember_recall_and_reflect_are_separate_and_contextual(self):
        mem=TrialMemory(sqlite3.connect(":memory:"))
        scene={"forward_distance_samples_m":[3,3,3]}
        receipt={"id":"failed-1","body":"test","purpose":"find out more","goal_velocity_x":.25,
                 "senses_before":scene,"evidence":{"attempted":True,"state":"goal_not_met",
                 "policy_trial_schema":1,"after":metrics()}}
        mem.remember(receipt,{"curiosity":.62},None)
        mem.remember(receipt,{"curiosity":.99},None)
        mem.remember(dict(receipt,id="not-verified",evidence={"attempted":True,"state":"goal_met",
                         "after":metrics(goal_met=True)}),{},None)
        recall=mem.recall("test",scene)
        self.assertEqual(recall["experiences"],1)
        self.assertEqual(recall["latest_failure"]["felt_before"]["curiosity"],.62)
        self.assertEqual(recall["latest_failure"]["facts"]["terminated_early"],4)
        self.assertIsNone(mem.recall("test",{"forward_distance_samples_m":[.9,1.,1.2]}))
        self.assertIsNone(mem.recall("other",scene))
        class Brain:
            def request(self,path,payload,timeout):
                assert "failed-1" in payload["prompt"]
                return {"content":json.dumps({"hypothesis":"4 runs stopped early; the cause is unconfirmed.","evidence_key":"terminated_early","test":"Check loss of support."})}
        reflection=reconsider(Brain(),scene,recall)
        self.assertEqual(reflection["from_failure_id"],"failed-1")
        self.assertNotIn("velocity_x",reflection)
