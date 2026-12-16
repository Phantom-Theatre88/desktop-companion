"""Test physical evidence separately from the avatar choosing/executing a grasp."""
import asyncio
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

from nerva.open_intent import OwnIntent
from nerva.outcome_evidence import physical_hand_readback
from run_akari_independent import IndependentGhost, accept, decide, observation
from test_akari_independent import BrainDouble


def result(row, *, step=0):
    return {"id":row["action"],"step":step,"object":row["object"],"world_status":"idle",
            "constraints_ok":True,"finish_physics_frame":row["physics_frame"]+1,
            "physical_hand_sample":{**row,"step":step},
            "endpoint_result":{"part":"leftHand","object":row["object"],"relation":"near_opposing_surfaces",
                               "state":"opposing_faces_not_available"}}


def decision(body):
    return {"id":body["id"],"step":body["step"],"object":body["object"],"intent":"body_effect",
            "endpoint_effect":{"part":"leftHand","relation":"near_opposing_surfaces"}}


class PhysicalHandFeedback(unittest.TestCase):
    def test_only_same_step_target_hand_and_recent_tick(self):
        row=dict(action="current",object="box",side="left",physics_frame=100,
                 state="opposing_contact",thumb_contact=True,index_contact=True,
                 retention={"state":"unverified"})
        body=result(row)
        cmd=decision(body)
        self.assertEqual(physical_hand_readback(cmd,body,"none_reported")["retention"],"unverified")
        for key,value in {"action":"foreign","object":"someone-else","side":"right","step":1,
                          "physics_frame":85,"index_contact":False,"retention":{"state":"lifted_with_fingers_only"}}.items():
            with self.subTest(key=key):
                other={**body,"physical_hand_sample":{**body["physical_hand_sample"],key:value}}
                self.assertIsNone(physical_hand_readback(cmd,other,"none_reported"))
        self.assertIsNone(physical_hand_readback(cmd,body,"safety_interlock"))
        self.assertIsNone(physical_hand_readback(cmd,{**body,"physical_hand_sample":{}}, "none_reported"))

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires local Godot")
    def test_native_witness_to_active_ghost_and_next_brain_packet(self):
        text=subprocess.check_output([os.environ["AKARI_TEST_GODOT"],"--headless","--path",
                  str(Path(__file__).resolve().parent),"--script","test_dynamic_retention_native.gd"],
                  text=True,timeout=20)
        records={}
        for line in text.splitlines():
            label,_,raw=line.partition(" ")
            if label.startswith("NATIVE_"):
                records[label]=json.loads(raw)
        self.assertEqual(set(records),{"NATIVE_TOUCH_JSON","NATIVE_HELD_JSON","NATIVE_LOSS_JSON"})
        prompts=[]
        class PacketWitness(BrainDouble):
            def form_purpose(self,packet):
                prompts.append(packet["previous_body"].get("physical_hand_evidence"))
                return OwnIntent("Consider what happened", "Wait")
        with tempfile.TemporaryDirectory() as t:
            ghost=IndependentGhost(Path(t)/"ghost.sqlite3")
            initial=observation({"visible":[]},0)
            ghost.last_scene=initial
            for i,(label,state) in enumerate((("NATIVE_TOUCH_JSON","unverified"),
                    ("NATIVE_HELD_JSON","lifted_with_fingers_only"),("NATIVE_LOSS_JSON","separated_and_fell"))):
                body=result(records[label],step=i)
                cmd=decision(body)
                ghost.pending=(initial["place"],ghost._event_wall,cmd)
                outcome=accept(ghost,body,cmd)
                self.assertIsNone(ghost.pending)
                self.assertEqual(outcome["physical_hand_evidence"]["retention"],state)
                self.assertNotEqual(outcome["intent_effect"]["state"],"achieved")
                asyncio.run(decide(ghost,PacketWitness(),observation({"visible":[]},i+1),outcome,"next"+str(i)))
                self.assertEqual(prompts[-1],ghost.last_body["physical_hand_evidence"])
