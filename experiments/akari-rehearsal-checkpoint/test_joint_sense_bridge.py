"""Real Godot traversal from the active Ghost to the rig and back. Brain inference is a fixture."""
import asyncio
from contextlib import closing
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest

from run_akari_independent import run
from nerva.open_intent import OwnIntent
from nerva.outcome_evidence import joint_sense_readback
from test_akari_independent import BrainDouble


class JointBridge(unittest.TestCase):
    def test_wrong_part_stale_and_protection_do_not_credit_motion(self):
        command={"id":"a","step":1,"intent":"sense_body","body_sense_part":"leftHand"}
        frame={"id":"a","step":1,"constraints_ok":True,
               "joint_sense_result":{"part":"leftHand","state":"measured","rotation_delta":[.019999,0.,0.,.9998]}}
        self.assertEqual(joint_sense_readback(command,frame,"none_reported")["state"],"measured")
        self.assertIsNone(joint_sense_readback(command,{**frame,"step":0},"none_reported"))
        self.assertEqual(joint_sense_readback(command,frame,"safety_interlock"),{"part":"leftHand","state":"guarded"})
        wrong={**frame,"joint_sense_result":{**frame["joint_sense_result"],"part":"rightHand"}}
        self.assertEqual(joint_sense_readback(command,wrong,"none_reported"),{"part":"leftHand","state":"unverified"})
        self.assertEqual(joint_sense_readback(command,{**frame,"joint_sense_result":{}},
                                             "none_reported")["state"],"unverified")

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires real Godot")
    def test_real_character_and_same_ghost_memory(self):
        parts=["leftHand","rightIndexDistal","leftToes","unmappedJoint"]
        class InferenceFixture(BrainDouble):
            calls=[]
            def form_purpose(self, packet):
                part=parts[len(self.calls)-1]
                return OwnIntent("Feel how this part responds", "sense my "+part)
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            n=asyncio.run(run(folder,os.environ["AKARI_TEST_GODOT"],True,len(parts),InferenceFixture))
            self.assertEqual(n,len(parts))
            for part,call in zip(parts,InferenceFixture.calls[1:]):
                receipt=call["previous_body"]["joint_sense"]
                self.assertEqual(receipt["part"],part)
                self.assertEqual(receipt["state"],"measured")
            with closing(sqlite3.connect(folder/"ghost.sqlite3")) as db:
                saved=json.loads(db.execute("SELECT payload FROM independent_outcome WHERE slot=1").fetchone()[0])
            self.assertEqual(saved["joint_sense"],{"part":"unmappedJoint","state":"unavailable"})

