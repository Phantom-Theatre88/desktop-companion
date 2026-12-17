import sqlite3
import tempfile
import unittest
from pathlib import Path
from nerva.step01_agent import ExperienceActor

class Step01AgentTest(unittest.TestCase):
    def test_contextual_trial_values_become_distinct_and_persist(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/"experience.sqlite"
            ctx=[.12]*16
            slow=[.16,1.,1.,0.,0.,0.,.8,1.]
            fast=[.81,1.,0.,1.,0.,0.,.3,1.]
            with sqlite3.connect(p) as db:
                actor=ExperienceActor(db)
                self.assertIsNone(actor.predict("virtual","brain",ctx,slow)["natural"])
                for n in range(36):
                    actor.learn(f"{n}-a","virtual","brain",ctx,fast,{"task":1.,"natural":.10,"economy":.99})
                    actor.learn(f"{n}-b","virtual","brain",ctx,slow,{"task":.94,"natural":.96,"economy":.6})
                actual=actor.choose("virtual","brain",ctx,[fast,slow])
                self.assertEqual(actual["index"],1)
                self.assertEqual(actual["why"],"learned context-action values")
                self.assertFalse(actor.learn("0-a","virtual","brain",ctx,fast,{"task":1.,"natural":1.,"economy":1.}))
            with sqlite3.connect(p) as db:
                actor=ExperienceActor(db)
                self.assertEqual(actor.choose("virtual","brain",ctx,[fast,slow]),actual)
                self.assertIsNone(actor.predict("virtual","ghost",ctx,slow)["natural"])
                actor.learn("another","virtual","ghost",ctx,slow,{"task":0.,"natural":None,"economy":.9})
                self.assertIsNone(actor.predict("virtual","ghost",ctx,slow)["economy"])


    def test_delayed_credit_is_linked_only_to_known_local_predecessor(self):
        with sqlite3.connect(":memory:") as db:
            l=ExperienceActor(db)
            ctx=[.2]*16
            act=[.1]*8
            vals={"task":.7,"natural":.9,"economy":None}
            l.learn("first","x","brain",ctx,act,vals,predecessor="unknown")
            l.learn("second","x","brain",ctx,[.5]*8,vals,predecessor="first")
            self.assertEqual(db.execute("SELECT id,actor FROM akari_step01_actor_transition").fetchall(),[("first","brain")])
            l.learn("third","y","brain",ctx,act,vals,predecessor="first")
            self.assertEqual(db.execute("SELECT count(*) FROM akari_step01_actor_transition").fetchone()[0],1)
