from pathlib import Path
from tempfile import TemporaryDirectory
import json
import os
import time
import unittest
from unittest.mock import patch
from nerva.conversation import Inbox
from nerva.open_intent import bind,formulate_body_request
from nerva.speaker_evidence import speaker_effect
from run_akari_independent import accept,run
from test_akari_independent import BrainDouble

class Brain(BrainDouble):
    def request(self,path,payload,timeout):
        if 'direct-body-translation-contract' not in payload.get("grammar",""):
            raise AssertionError("only body translation is stubbed")
        return {"content":'{"translation":"Come here, AKARI."}'}

def person(id,verified=False):
    return {"id":id,"kind":"person","visibility":"visible",
            "call_binding":"same_text_sender" if verified else None}

class SpeakerGoal(unittest.TestCase):
    def test_nearby_person_is_not_a_substitute_for_the_caller(self):
        sight=[person("closer-person"),person("caller",True)]
        wanted=formulate_body_request(Brain(),{"visible":sight},"こっちに来て。")
        self.assertEqual(bind(wanted,sight,True)[0]["object"],"caller")
        self.assertEqual(bind(wanted,[sight[0]],True),(None,"speaker_not_located"))
        self.assertEqual(bind(wanted,[sight[1],person("other-caller",True)],True),
                         (None,"speaker_not_located"))

    def test_target_approaching_by_itself_does_not_count(self):
        command={"id":"test","step":1,"object":"caller","intent":"reach_speaker"}
        payload={**command,"constraints_ok":True,"speaker_readback":{
            "target":"caller","state":"arrived","visible":True,"start_range_m":.90,
            "final_range_m":.60,"settled_s":.3,"body_net_m":[0.,0.],"steps":[]}}
        self.assertEqual(speaker_effect(command,payload,"none_reported")["reason"],
                         "speaker_motion_is_not_akari_motion")
        self.assertIsNone(speaker_effect(command,{**payload,"object":"another"},"none_reported"))

class SpeakerNative(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires real Godot")
    async def test_goal_reaches_identified_speaker_and_stops(self):
        for x,z in ((.06,.94),(.25,.86)):
            with self.subTest(x=x,z=z):
                e=await self.check({"id":"person-caller","xz":[x,z],"text_speaker":True})
                self.assertEqual(e["state"],"achieved",e)
                self.assertGreater(e["body_travel_m"],.05)
                self.assertGreaterEqual(e["footfalls"],1)

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires real Godot")
    async def test_losing_caller_does_not_switch_to_other_person(self):
        e=await self.check({"id":"person-caller","xz":[.06,.94],"text_speaker":True,"until_s":4.8})
        self.assertEqual(e["reason"],"speaker_lost",e)
        self.assertNotEqual(e["state"],"achieved")
        receipt=self.last_measured_receipt
        self.assertGreaterEqual(receipt["motion_observations"],2)
        self.assertEqual(receipt["intervention"],"safety_interlock")
        self.assertEqual(receipt["credit"],"intervened")

    async def check(self,caller):
        actors=[{"id":"person-bystander","xz":[-.65,.76]},caller]
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/"approved.txt").write_text("Local body verification\n")
            (folder/"input.txt").write_text(":体 こっちに来て。\n")
            env=folder/"environment";env.mkdir()
            (env/"world-clock.json").write_text(json.dumps({
                "version":1,"epoch_ms":int(time.time()*1000),"seed":3,"beat_ms":4800,
                "room_motion":{"first_move_s":55},"room_people":actors}))
            with Inbox(folder) as b:
                b.register("身体確認",folder,["approved.txt"])
            measured=[]
            def collect(ghost,actual,command):
                out=accept(ghost,actual,command)
                self.assertIs(ghost.last_body,out)
                measured.append(out.get("intent_effect"))
                self.last_measured_receipt=out["evidence"]
                return out
            with (folder/"input.txt").open() as inp,patch("run_akari_independent.accept",collect):
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,1,Brain,
                                           desk_project="身体確認",desk_stream=inp),1)
            self.assertEqual(len(measured),1)
            self.assertIsNotNone(measured[0])
            self.assertEqual(measured[0]["target"],"person-caller")
            return measured[0]
