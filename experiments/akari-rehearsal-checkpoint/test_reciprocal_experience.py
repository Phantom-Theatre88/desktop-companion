import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from nerva.physics_training import run
from nerva.reciprocal_experience import ReciprocalExperience,ROLES,SIZE

class ReciprocalExperienceTest(unittest.TestCase):
    def test_unknown_stays_unknown_and_reopen_retains_three_role_updates(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root)/"state.db"
            with sqlite3.connect(p) as db:
                a=ReciprocalExperience(db)
                features={k:[.1*i]*SIZE for i,k in enumerate(ROLES,1)}
                for i in range(8):
                    a.fit(str(i),"body",features,{"task":0.,"natural":None,"economy":None})
                first={k:a.predict(k,"body",v) for k,v in features.items()}
                self.assertTrue(all(x["prediction"]["natural"] is None for x in first.values()))
            with sqlite3.connect(p) as db:
                a=ReciprocalExperience(db)
                self.assertEqual(first,{k:a.predict(k,"body",v) for k,v in features.items()})
                for i in range(10):a.fit("different"+str(i),"body",features,
                    {"task":1.,"natural":.91,"economy":.7})
                for k,v in features.items():
                    b=a.predict(k,"body",v)
                    self.assertGreater(b["prediction"]["task"],first[k]["prediction"]["task"])
                    self.assertIsNotNone(b["prediction"]["natural"])
                self.assertEqual(a.fit("different0","body",features,{"task":0.,"natural":0.,"economy":None}),{})

    def test_real_entrypoint_coordinator_feeds_back_synthetic_outcomes(self):
        class Brain:
            prompts=[]
            def __init__(self,_):pass
            def __enter__(self):return self
            def __exit__(self,*args):pass
            def request(self,path,data,timeout):
                self.prompts.append(data["prompt"])
                if "akari-active-trial-contract" in data["grammar"]:
                    return {"content":json.dumps({"hypotheses":["A narrow speed range lost support.",
                        "The previous goal overwhelmed the body's balance."],"tests":[
                        {"why":"Compare support across a gentler goal.","velocity_x":.14,
                         "metric":"terminated_early_fraction","predictions":[.1,.9]},
                        {"why":"Test whether a small change reverses falls.","velocity_x":.33,
                         "metric":"terminated_early_fraction","predictions":[.3,.5]}]})}
                return {"content":json.dumps({"purpose":"Explore the available space.","velocity_x":.20})}
        class Body:
            contexts=[]
            def __init__(self,*args,**kwargs):pass
            def observe(self):return {"forward_distance_samples_m":[3,3,3],"feet_on_floor":[True,True]}
            def set_learning_context(self,**k):self.contexts.append(k)
            def attempt(self,goal,*,learn):
                good=abs(goal-.2)>.025
                result={"goal_met":good,"terminated_early":0 if good else 8,
                        "wall_contacts":0,"median_forward_m":.35,"median_slip_m":.02,"median_sim_time_s":5.4 if good else 1.1,
                        "median_velocity_m_s":.13 if good else .28,"naturalness_mean":.85 if good else .51,
                        "efficiency_mean":.58}
                return {"attempted":True,"goal_velocity_x":goal,"policy_trial_schema":1,
                        "candidate_after":result,"after":result,"held_out_seeds":list(range(8)),
                        "candidate_weight_sha256":"synthetic","state":"goal_met" if good else "goal_not_met"}
        with tempfile.TemporaryDirectory() as root:
            rs=run(Path(root),2,brain_factory=Brain,learner_factory=Body,natural_corpus="synthetic-context-only",learn=False)
        self.assertEqual(rs[0]["goal_velocity_x"],.2)
        self.assertEqual(rs[1]["goal_velocity_x"],.14)
        self.assertEqual(set(rs[1]["three_role_learning"]),set(ROLES))
        self.assertEqual(rs[1]["brain_ghost_choice_updated"],{"brain":True,"ghost":True})
        self.assertIn("reciprocal_own_experience",Brain.prompts[-1])
        self.assertIsNone(Body.contexts[0]["experience_expectation"])
        self.assertIsNotNone(Body.contexts[1]["experience_expectation"])
        self.assertEqual(rs[1]["brain_trial_result"]["observed"]["terminated_early_fraction"],0.)
