import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from nerva.outcome_evidence import inspection_effect
from run_akari_independent import run
from test_akari_independent import BrainDouble


class InspectionEffect(unittest.TestCase):
    def test_motion_or_world_ack_alone_does_not_establish_effect(self):
        cmd={"id":"intent","step":0,"intent":"inspect","object":"item"}
        frame={"id":"intent","step":0,"object":"item","world_status":"observed",
               "constraints_ok":True,"head_yaw":.42,"requested_yaw":.48,
               "inspection_view":{"relative_m":[.4,0.,1.3]}}
        self.assertEqual(inspection_effect(cmd,frame,"none_reported")["state"],"achieved")
        for variant in ({**frame,"inspection_view":{}},{**frame,"head_yaw":.9}):
            self.assertEqual(inspection_effect(cmd,variant,"none_reported")["state"],"unconfirmed")
        self.assertIsNone(inspection_effect(cmd,{**frame,"object":"other"},"none_reported"))
        self.assertIsNone(inspection_effect(cmd,{**frame,"step":1},"none_reported"))
        self.assertEqual(inspection_effect(cmd,frame,"safety_interlock")["state"],"blocked")
        self.assertEqual(inspection_effect(cmd,{**frame,"world_status":"occluded"},"none_reported")["state"],
                         "not_achieved")

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"needs real Godot")
    def test_ghost_picks_inspection_and_receives_sensed_effect_in_real_godot(self):
        class NoSuggestion(BrainDouble):
            calls=[]
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            self.assertEqual(asyncio.run(run(folder,os.environ["AKARI_TEST_GODOT"],True,3,NoSuggestion)),3)
            with closing(sqlite3.connect(folder/"ghost.sqlite3")) as db:
                final=json.loads(db.execute("SELECT payload FROM independent_outcome WHERE slot=1").fetchone()[0])
            records=[c["previous_body"] for c in NoSuggestion.calls[1:]]+[final]
            did=next((r for r in records if r.get("choice_source")=="ghost" and
                       r.get("intent_effect",{}).get("state")=="achieved"),None)
            self.assertIsNotNone(did,records)
            self.assertEqual(did["intent_effect"]["target"],did["object"])
            self.assertEqual(did["intent_effect"]["intended"],"see_target")

