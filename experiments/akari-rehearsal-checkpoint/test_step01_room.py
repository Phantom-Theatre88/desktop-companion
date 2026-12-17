import sqlite3
import unittest
from nerva.open_intent import OwnIntent
from nerva.step01_room import RoomLearning

class Step01RoomTest(unittest.TestCase):
    def test_room_learning_observes_and_reuses_matched_autonomous_effect(self):
        db=sqlite3.connect(":memory:")
        a=RoomLearning(db)
        senses={"place":"original-room","visible":[]}
        heart={"mood":.6,"curiosity":.5,"attention":.5,"comfort":.5,"sleepiness":.1}
        action=OwnIntent("See what is behind the object.","Move the viewpoint.",effect=None)
        proposed={}
        self.assertFalse(a.think(senses,heart.copy(),proposed))
        self.assertIs(a.choose("t-1",[action]),action)
        self.assertTrue(a.learn({"id":"t-1","choice_source":"brain_ghost"},
                                {"intervention":"none_reported"},{"state":"not_achieved"}))
        self.assertTrue(a.think(senses,heart.copy(),proposed))
        self.assertIn("expected_trial_consequences",proposed)
        self.assertIsNone(proposed["expected_body_consequences"]["natural"])
        self.assertIn("learned_attention_in_this_scene",proposed)
        a.choose("t-2",[action])
        self.assertTrue(a.learn({"id":"t-2","choice_source":"brain_ghost"},
                               {"intervention":"none_reported"},{"state":"achieved"}))
        trace=db.execute("SELECT id FROM akari_step01_actor_transition WHERE actor='brain'").fetchone()
        self.assertEqual(trace[0],"t-1")
        a.think(senses,heart.copy(),{})
        a.choose("t-3",[action])
        self.assertFalse(a.learn({"id":"t-3","choice_source":"brain_ghost"},
                                {"intervention":"safety_interlock"},{"state":"not_achieved"}))

    def test_does_not_translate_an_explicit_user_request_or_learn_from_it(self):
        with sqlite3.connect(":memory:") as db:
            a=RoomLearning(db)
            ghost={"mood":.6,"attention":.5}
            a.think({"place":"room"},ghost,{})
            request=OwnIntent("Check the caller.","Move toward the caller.",request="こっちに来て")
            self.assertIs(a.choose("user",[request]),request)
            self.assertFalse(a.learn({"id":"user","choice_source":"brain_ghost"},
                                    {"intervention":"none_reported"},{"state":"achieved"}))
