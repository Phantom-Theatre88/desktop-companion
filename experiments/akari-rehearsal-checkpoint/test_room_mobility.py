import math
import sqlite3
import os
from pathlib import Path
import random
import unittest
from tempfile import TemporaryDirectory
from contextlib import closing
from unittest.mock import patch

from run_akari_independent import IndependentGhost, accept, run, observation
from nerva.self_direction import validate
from nerva.body_learning import BodyLearning
from test_akari_independent import BrainDouble

class BodyLearningTest(unittest.IsolatedAsyncioTestCase):
    def test_ordinary_brain_cannot_select_built_in_movement(self):
        visible=[{'id':'a','visibility':'visible','route_observed':'clear'}]
        self.assertIsNone(validate({'verb':'approach','target':'a','purpose':'see it'},visible,{},mobility=True)[0])
        self.assertIsNone(validate({'verb':'reposition','target':'a','purpose':'see it'},visible,{},mobility=True)[0])
        self.assertIsNone(validate({'verb':'sense_body','target':'a','purpose':'see it'},visible,{},mobility=True)[0])
        self.assertEqual(validate({'verb':'sense_body','target':'','purpose':'understand my body'},visible,{},mobility=True)[0].verb,'sense_body')

    def test_missing_or_invalid_body_signal_is_not_fabricated(self):
        raw={"visible":[],"room_mobility":{"heading":0.}}
        self.assertNotIn("own_body_sense",observation(raw,0))
        raw["own_body_sense"]={"motor_available":True,"pelvis_local_m":[0.,1.,0.],
            "left_hand_relative_to_shoulder_m":[0.,-.4,0.],
            "left_forearm_relative_angles_rad":[float("nan"),0.,0.]}
        self.assertNotIn("own_body_sense",observation(raw,1))
        raw["own_body_sense"]["left_forearm_relative_angles_rad"]=[.05,0.,0.]
        self.assertEqual(observation(raw,2)["own_body_sense"]["left_forearm_relative_angles_rad"],[.05,0.,0.])

    def test_no_experience_from_an_intervention_or_unverified_motion(self):
        with TemporaryDirectory() as temp:
            ghost=IndependentGhost(Path(temp)/"ghost.sqlite3")
            with closing(ghost.memory):
                m=ghost.proprioception
                self.assertIsNone(m.predict([.1,0.]))
                self.assertFalse(m.remember("invalid",{"intervened":True,"angles_rad":[.1,0.],"hand_shift_m":[.02,0.,0.]},[.1,0.]))
                self.assertFalse(m.remember("wrong-angle",{"intervened":False,"angles_rad":[.08,.08],"hand_shift_m":[.02,0.,0.]},[.1,0.]))
                self.assertEqual(m.samples(),0)

    def test_inverse_comes_from_measurement_and_not_a_fixed_mapping(self):
        with closing(sqlite3.connect(":memory:")) as db:
            m=BodyLearning(db,random.Random(1))
            self.assertIsNone(m.choose_input([.012,.0,.0]))
            for i,(a,b) in enumerate(((.12,0.),(-.12,0.),(0.,.12),(0.,-.12))):
                self.assertTrue(m.remember(str(i),{"intervened":False,"angles_rad":[a,b],
                    "hand_shift_m":[b*.2,a*.21,0.]},[a,b]))
            a,b=m.choose_input([.012,.016,0.])
            self.assertAlmostEqual(a,.016/.21,delta=.003)
            self.assertAlmostEqual(b,.012/.2,delta=.003)

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires local Godot and avatar")
    async def test_observes_real_character_and_predicts_new_inputs_after_restart(self):
        class Trial(BrainDouble):
            def form_purpose(self, packet):
                sensed=packet["own_body_sense"]
                assert sensed and sensed["motor_available"] is True
                assert len(sensed["pelvis_local_m"])==3
                assert packet["body_sense_limits"]["floor_contact"] is None
                return {'verb':'sense_body','target':'','purpose':'Learn what my own hand does'}
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            collected=[]
            rng=random.Random(1027)
            def collect(g,b,c):
                result=accept(g,b,c)
                collected.append(result.get('proprioception'))
                return result
            original=BodyLearning.__init__
            def seeded(learner,db):
                original(learner,db,rng)
            def no_support(raw,step):
                seen=observation(raw,step)
                seen.pop("whole_support",None)
                return seen
            with patch("run_akari_independent.accept",collect), patch.object(BodyLearning,"__init__",seeded), patch("run_akari_independent.observation",no_support):
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,12,Trial),12)
                before=len(collected)
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,4,Trial,motor_mode='frozen'),4)
            directed=[r for r in collected[:before] if r and r["effect_goal_m"] is not None]
            self.assertTrue(directed,collected)
            errors_goal=[math.dist(x["effect_goal_m"],x["hand_shift_m"]) for x in directed]
            zero_goal=[math.hypot(*x["effect_goal_m"]) for x in directed]
            self.assertLess(sum(errors_goal),sum(zero_goal)*.6)
            print("MEASURED_SELF_SELECTED_EFFECT",len(directed),sum(errors_goal)/len(directed),sum(zero_goal)/len(directed),flush=True)
            held=collected[before:]
            self.assertEqual(len(held),4)
            for r in held:
                self.assertIsNotNone(r, collected)
                self.assertFalse(r["saved"])
                self.assertIsNotNone(r["prediction_before"])
            errors=[math.dist(x["prediction_before"],x["hand_shift_m"]) for x in held]
            blank=[math.hypot(*x["hand_shift_m"]) for x in held]
            print("MEASURED_ARM_PREDICTION",sum(errors)/len(errors),sum(blank)/len(blank),[(x["angles_rad"],x["hand_shift_m"]) for x in held],flush=True)
            self.assertGreater(sum(blank),.012)
            self.assertLess(sum(errors),sum(blank)*.45)
            self.assertEqual(len({tuple(x["angles_rad"]) for x in held}),4)
            g=IndependentGhost(folder/"ghost.sqlite3")
            with closing(g.memory):
                self.assertGreaterEqual(g.proprioception.samples(),8)

