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

    def test_look_request_without_current_target_is_not_credited(self):
        command={"intent":"approach","object":"target"}
        payload={"constraints_ok":True,"world_status":"path_interrupted",
                 "daily_motion":{"guard":True,"revision":{"action":"observe","applied_s":1.1}}}
        receipt=evidence(command,payload)
        self.assertIsNone(receipt["motion_revision"])
        self.assertNotEqual(receipt["ghost"]["choice"],"ghost_requested_observation_during_motion")
        payload["daily_motion"]["revision"]["observed_target"]="new-observed-object"
        self.assertEqual(evidence(command,payload)["ghost"]["choice"],
                         "ghost_requested_observation_during_motion")

