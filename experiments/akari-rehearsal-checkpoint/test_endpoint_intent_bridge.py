import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from nerva.open_intent import OwnIntent
from nerva.outcome_evidence import endpoint_effect
from run_akari_independent import run
from test_akari_independent import BrainDouble


class EndpointBridge(unittest.TestCase):
    def test_nonmatching_displacement_and_stale_result(self):
        command={"id":"a","step":1,"intent":"body_effect",
                 "endpoint_effect":{"part":"rightHand","direction":"forward"}}
        raw={"id":"a","step":1,"constraints_ok":True,
             "endpoint_result":{"part":"rightHand","direction":"forward","state":"measured","delta_m":[0.,0.,-.012]}}
        self.assertEqual(endpoint_effect(command,raw,"none_reported")["state"],"not_achieved")
        self.assertIsNone(endpoint_effect(command,{**raw,"step":0},"none_reported"))
        self.assertEqual(endpoint_effect(command,raw,"safety_interlock")["state"],"blocked")

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires real Godot")
    def test_a_hand_and_the_other_foot_meet_the_intended_effect(self):
        cases=[("move my left hand slightly forward","leftHand","forward","achieved"),
               ("lift my right toes slightly","rightToes","up","achieved"),
               ("move my right toes slightly forward","rightToes","forward","not_achieved")]
        class InferenceFixture(BrainDouble):
            calls=[]
            def form_purpose(self, _packet):
                self_case=cases[len(self.calls)-1]
                return OwnIntent(self_case[0],self_case[0])
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            n=asyncio.run(run(folder,os.environ["AKARI_TEST_GODOT"],True,len(cases),InferenceFixture))
            self.assertEqual(n,len(cases))
            with closing(sqlite3.connect(folder/"ghost.sqlite3")) as db:
                last=json.loads(db.execute("SELECT payload FROM independent_outcome WHERE slot=1").fetchone()[0])
            records=[c["previous_body"] for c in InferenceFixture.calls[1:]]+[last]
            for (_text,part,direction,expected),record in zip(cases,records):
                effect=record.get("intent_effect")
                print("ENDPOINT_RECEIPT",effect,flush=True)
                self.assertIsNotNone(effect,record)
                self.assertEqual((effect["part"],effect["direction"],effect["state"]),(part,direction,expected),effect)

