import asyncio
import json
import os
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from run_akari_independent import IndependentGhost, decide, observation, receive_ongoing, accept, run
from nerva.outcome_evidence import evidence
from test_akari_independent import BrainDouble


class OngoingMotion(unittest.IsolatedAsyncioTestCase):
    async def test_unseen_target_is_not_sent_as_currently_visible_and_decision_precedes_finish(self):
        class Brain(BrainDouble):
            def form_purpose(self, packet):
                if "motion_observation" in packet:
                    assert packet["visible"]==[]
                    assert packet["current_purpose"]=="read the markings"
                    return {"verb":"wait","target":"","purpose":"I lost the object"}
                return {"verb":"approach","target":"observed-object","purpose":"read the markings"}
        class Port:
            async def action_events(self, app, command, deadline):
                for number in (1,2):
                    yield "observation",{"seq":number,"target":"observed-object",
                        "target_visible":number==1,"route_clear":number==1,
                        "observed_s":float(number),"is_moving":True,"traveled_m":.11}
                await asyncio.wait_for(self.sent.wait(),1.)
                yield "finish",{"id":command["id"],"step":command["step"],"object":command["object"],
                    "constraints_ok":True,"world_status":"path_interrupted",
                    "locomotion":{"distance_advanced_m":.12,"detail_visible":False},
                    "daily_motion":{"guard":True, "revision":{
                        "action":self.revision["action"],"observed_s":2.,"applied_s":2.3}}}
            async def send(self, channel, revision):
                self.revision=revision
                self.sent.set()
        with TemporaryDirectory() as temp:
            ghost=IndependentGhost(Path(temp)/"memory.sqlite3")
            with closing(ghost.memory):
                ghost.runtime.curiosity=.9
                ghost.runtime.sleepiness=.0
                seen=observation({"visible":[{"id":"observed-object","visibility":"visible",
                    "kind":"item","distance":1.,"brightness":.8,"route_observed":"clear"}]},4)
                brain=Brain()
                command=await decide(ghost,brain,seen,None,"live-motion")
                self.assertEqual(command["intent"],"approach")
                port=Port()
                port.sent=asyncio.Event()
                result=await receive_ongoing(port,None,brain,ghost,seen,command,3.)
                self.assertEqual(port.revision,{"id":"live-motion","step":4,"seq":2,"action":"withdraw"})
                receipt=accept(ghost,result,command)["evidence"]
                self.assertEqual(receipt["intervention"],"safety_interlock")
                self.assertEqual(receipt["ghost"]["choice"],"ghost_withdrew_during_motion")
                self.assertNotEqual(receipt["credit"],"self_performed")

    def test_unapplied_revision_cannot_claim_ghost_withdrawal(self):
        command={"intent":"approach","object":"target"}
        actual={"constraints_ok":True,"world_status":"path_interrupted",
                "daily_motion":{"guard":True,"revision":{"action":"withdraw","observed_s":1.}}}
        receipt=evidence(command,actual)
        self.assertIsNone(receipt["motion_revision"])
        self.assertIsNone(receipt["ghost"]["withdrawn_target"])


    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires local Godot and avatar")
    async def test_ordinary_room_moving_object_interrupts_measured_walk(self):
        from world_clock import open_world
        class Observer(BrainDouble):
            perceptions=[]
            def form_purpose(self, packet):
                if "motion_observation" in packet:
                    self.perceptions.append(packet)
                    prop=next((o for o in packet["visible"] if o.get("id")=="room-moving-shape"),None)
                    if prop and not packet["motion_observation"]["route_clear"]:
                        return {"verb":"inspect","target":prop["id"],"purpose":"See what is moving in the room"}
                    return None
                if not packet["previous_body"]:
                    return {"verb":"approach","target":"fixture_label","purpose":"Read its markings"}
                assert packet["prior_room_changes"][0]["when"]=="previously_observed"
                assert packet["prior_room_changes"][0]["event"]=="route_interrupted"
                # The evaluator tries leaving it alone. The surviving Ghost
                # goal, not a second prescribed decision, should carry forward.
                return {"verb":"wait","target":"","purpose":"Wait for a moment"}
        # Use a repeatable room trajectory, not a staged body action or result.
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            world=open_world(folder/"environment")
            data=json.loads(world.read_text())
            data["test_fixture_z"]=1.33
            data["room_motion"]={"first_move_s":.74,"crossing_s":.85,"center_hold_s":4.,"depth_m":.75}
            world.write_text(json.dumps(data))
            receipts=[]
            def collect(ghost,body,command):
                receipt=accept(ghost,body,command)
                receipts.append(receipt)
                return receipt
            with patch("run_akari_independent.accept",collect):
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,2,Observer),2)
            first=receipts[0]["evidence"]
            self.assertEqual(first["world"]["status"],"path_interrupted")
            self.assertEqual(first["intervention"],"safety_interlock")
            self.assertFalse(first["world"]["contact_observed"])
            self.assertGreater(first["body"]["travel_m"],.015)
            self.assertIsNotNone(first["world"]["stop_delay_s"])
            self.assertEqual(first["world"]["obstacle_observed"]["optics"]["shape"],"rectangular")
            self.assertEqual(first["ghost"]["choice"],"ghost_observed_during_motion")
            self.assertEqual(first["motion_revision"]["action"],"observe")
            self.assertEqual(first["motion_revision"]["observed_target"],"room-moving-shape")
            self.assertNotEqual(first["credit"],"self_performed")
            self.assertTrue(any(not p["motion_observation"]["route_clear"] for p in Observer.perceptions))
            self.assertEqual(receipts[1]["object"],"room-moving-shape")
            self.assertEqual(receipts[1]["world_status"],"observed")
            again=IndependentGhost(folder/"ghost.sqlite3")
            with closing(again.memory):
                after=again.room_history({"place":"akari-room","visible":[]})
                self.assertEqual(after[0]["event"],"route_interrupted")
                self.assertFalse(after[0]["seen_now"])
                self.assertEqual(again.room_history({"place":"different-room","visible":[]}),[])
