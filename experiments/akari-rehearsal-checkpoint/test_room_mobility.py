import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from contextlib import closing

from run_akari_independent import IndependentGhost, accept, run
from nerva.self_direction import validate, propose
from nerva.ollama_local import schema_for
from test_akari_independent import BrainDouble
from world_clock import open_world

def proposal(turn, stride):
    return {"verb":"reposition","target":"","purpose":"look from a different place",
            "turn_deg":turn,"stride_cm":stride}

class MobilityTest(unittest.IsolatedAsyncioTestCase):
    def test_boundary(self):
        self.assertIsNone(validate(proposal(45,20),[],{})[0])
        self.assertIsNone(validate(proposal(91,20),[],{},mobility=True)[0])
        self.assertIsNone(validate(proposal(40,True),[],{},mobility=True)[0])
        self.assertIsNone(validate(proposal(0,0),[],{},mobility=True)[0])
        self.assertIsNone(validate({**proposal(60,20),"target":"not-seen"},[],{},mobility=True)[0])
        self.assertEqual(validate(proposal(0,-12),[],{},mobility=True)[0].stride_cm,-12)

    def test_local_model_transport_exposes_only_available_body_actions(self):
        class Capture:
            def request(self, path, payload, timeout):
                self.schema=schema_for(payload["grammar"])
                return {"content":"{}"}
        model=Capture()
        propose(model,{})
        self.assertNotIn("anyOf",model.schema)
        propose(model,{"body_heading_deg":0})
        move=model.schema["anyOf"][1]
        self.assertEqual(move["properties"]["verb"]["enum"],["reposition"])
        self.assertEqual(move["properties"]["stride_cm"]["minimum"],-15)

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires local Godot and avatar")
    async def test_normal_character_returns_measured_signed_displacement(self):
        class Trial(BrainDouble):
            def form_purpose(self, packet):
                if not packet["previous_body"]:
                    return proposal(55,24)
                assert packet["body_heading_deg"]==55, packet
                actual=packet["previous_body"]["evidence"]["body"]
                assert actual["displacement_xz_m"][0]>.12, actual
                return proposal(0,-12)
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            world=open_world(folder/"environment")
            data=json.loads(world.read_text())
            data["room_motion"]={"first_move_s":22.,"static_items":["fixture_label"]}
            world.write_text(json.dumps(data))
            receipts=[]
            def collect(ghost, body, command):
                receipt=accept(ghost, body, command)
                receipts.append(receipt)
                return receipt
            with patch("run_akari_independent.accept",collect), patch("run_akari_independent.allows_desk_talk",return_value=False):
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,2,Trial),2)
            first,second=[r["evidence"] for r in receipts]
            self.assertEqual([r["verb"] for r in receipts], ["reposition","reposition"])
            self.assertEqual(first["credit"],"self_performed")
            self.assertAlmostEqual(first["body"]["turn_deg"],55.,places=1)
            self.assertGreater(first["body"]["displacement_xz_m"][0],.12)
            self.assertLess(second["body"]["displacement_xz_m"][0],-.06)
            self.assertLess(second["body"]["displacement_xz_m"][1],-.035)
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                self.assertEqual(ghost.last_body["attempted_movement"],{"turn_deg":0,"stride_cm":-12})
                self.assertEqual(ghost.last_body["evidence"]["body"],second["body"])
                recalled=ghost.mobility_history({"place":"akari-room"})
                self.assertEqual([r["body"] for r in recalled],[second["body"],first["body"]])
                self.assertEqual(ghost.mobility_history({"place":"another-room"}),[])

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires local Godot and avatar")
    async def test_normal_body_interlock_never_credits_blocked_stride(self):
        class Trial(BrainDouble):
            def form_purpose(self, packet):
                return proposal(0,-15)
        with TemporaryDirectory() as temp:
            receipts=[]
            def collect(ghost, body, command):
                record=accept(ghost,body,command)
                receipts.append(record)
                return record
            with patch("run_akari_independent.accept",collect):
                self.assertEqual(await run(Path(temp),os.environ["AKARI_TEST_GODOT"],True,2,Trial),2)
            blocked=receipts[-1]["evidence"]
            self.assertEqual(blocked["intervention"],"safety_interlock")
            self.assertLessEqual(sum(r["evidence"]["body"]["travel_m"] for r in receipts),.18)
            self.assertEqual(blocked["credit"],"intervened")

