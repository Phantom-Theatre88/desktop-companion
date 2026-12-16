import asyncio
import os
import random
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from run_akari_independent import IndependentGhost, accept, decide, observation, run
from nerva.viewpoint_evidence import result
from nerva.open_intent import OwnIntent
from nerva.whole_body import WholeBody
from nerva.ollama_local import schema_for
from nerva.self_direction import BODY_GRAMMAR
from test_akari_independent import BrainDouble

class WantsView(BrainDouble):
    received=[]
    def form_purpose(self,packet):
        self.received.append(packet.get("previous_body"))
        if packet.get("previous_body") and "viewpoint" in packet["previous_body"]:
            return {"verb":"wait","target":"","purpose":"Consider what I experienced."}
        return {"verb":"change_view","target":"","purpose":"I want to see the room from another position."}

class ViewpointIntentTest(unittest.IsolatedAsyncioTestCase):
    async def test_body_unavailable_roundtrips_to_next_decision(self):
        with tempfile.TemporaryDirectory() as d:
            g=IndependentGhost(Path(d)/"ghost.sqlite3")
            b=WantsView()
            self.assertIn("change_view",schema_for(BODY_GRAMMAR)["properties"]["verb"]["enum"])
            raw={"visible":[],"place":"room","room_mobility":{"heading":0}}
            command=await decide(g,b,observation(raw,0),None,"view-one")
            self.assertEqual(command["intent"],"change_view")
            receipt=accept(g,{"id":"view-one","step":0,"object":"","constraints_ok":True,
                             "world_status":"viewpoint_unavailable"},command)
            self.assertEqual(receipt["viewpoint"]["purpose"],command["purpose"])
            self.assertEqual(receipt["viewpoint"]["status"],"no_confirmed_position_change")
            await decide(g,b,observation(raw,1),receipt,"view-two")
            self.assertEqual(b.received[-1]["viewpoint"],receipt["viewpoint"])

    async def test_human_safety_never_sends_viewpoint(self):
        class Unsafe(WantsView):
            priority="human_safety"
        with tempfile.TemporaryDirectory() as d:
            g=IndependentGhost(Path(d)/"ghost.sqlite3")
            raw={"visible":[{"id":"item","visibility":"visible","kind":"item","brightness":.8,"distance":1.2}],
                 "place":"room","room_mobility":{"heading":0}}
            command=await decide(g,Unsafe(),observation(raw,0),None,"safe-one")
            self.assertNotEqual(command["intent"],"change_view")

    def test_sight_alone_and_slide_do_not_claim_new_view(self):
        command={"purpose":"look from elsewhere","object":"known"}
        actual={"world_status":"viewpoint_shifted","constraints_ok":True,
                "viewpoint":{"before_ids":["known"],"after_ids":["known","other"],"sight_sampled":True}}
        stats={"support_geometry":{"persisted_position":True,"slide_or_unverified":False,
                                    "root_delta_m":[.035,0.,.025]}}
        self.assertEqual(result(command,actual,stats,True)["gained_observations"],["other"])
        self.assertEqual(result(command,actual,stats,False)["status"],"guarded")
        stats["support_geometry"]["slide_or_unverified"]=True
        self.assertEqual(result(command,actual,stats,True)["status"],"no_confirmed_position_change")

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"needs real Godot")
    async def test_real_character_does_not_substitute_inspection(self):
        with tempfile.TemporaryDirectory() as d:
            records=[]
            def receive(g,body,cmd):
                out=accept(g,body,cmd)
                records.append(out)
                return out
            with patch("run_akari_independent.accept",receive):
                await run(Path(d),os.environ["AKARI_TEST_GODOT"],True,2,WantsView)
            self.assertEqual(records[0]["verb"],"change_view")
            print("VIEWPOINT_ROUND_TRIP",records[0]["viewpoint"],flush=True)
            self.assertIn(records[0]["world_status"],{"viewpoint_shifted","viewpoint_unavailable","viewpoint_guarded"})
            self.assertEqual(WantsView.received[-1]["viewpoint"],records[0]["viewpoint"])


    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"room"/"room.glb").is_file(),"needs Godot and private original room")
    async def test_retained_support_is_used_for_original_room_vantage(self):
        # Hold AKARI's earlier expressed purpose fixed here. This verifies
        # the physical path, not whether the model chose it spontaneously.
        class Vantage(BrainDouble):
            def form_purpose(self,packet):
                return OwnIntent("I want to see the room from another position.","change my viewpoint")
        with tempfile.TemporaryDirectory() as d:
            entries=[]
            original=WholeBody.__init__
            rng=random.Random(210156)
            def init(self,db):
                original(self,db,rng)
            def collect(g,body,cmd):
                out=accept(g,body,cmd)
                if cmd["intent"]=="change_view":
                    entries.append(out)
                return out
            with patch("run_akari_independent.accept",collect),patch.object(WholeBody,"__init__",init):
                self.assertEqual(await run(Path(d),os.environ["AKARI_TEST_GODOT"],True,18,
                                           Vantage,original_room=True),18)
            retained=[x for x in entries if (x.get("whole_body_experience") or {}).get(
                "support_geometry",{}).get("persisted_position")]
            print("ACTUAL_RETAINED_VANTAGE", [(x["viewpoint"]["status"],
                  x["whole_body_experience"]["support_geometry"]["root_delta_m"]) for x in retained],flush=True)
            self.assertTrue(retained, "A safe measured vantage change should not always be reset")
            self.assertTrue(all(x["world_status"]=="viewpoint_shifted" for x in retained))
            self.assertTrue(all(not x["whole_body_experience"]["support_geometry"]["load_transfer_confirmed"]
                                for x in retained))
