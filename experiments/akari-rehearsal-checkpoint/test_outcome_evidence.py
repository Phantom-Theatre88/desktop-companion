import asyncio
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nerva.outcome_evidence import evidence, for_ghost
from run_akari_independent import IndependentGhost, observation, decide, accept
from test_akari_independent import BrainDouble


class OutcomeEvidenceTest(unittest.TestCase):
    def test_arm_guard_is_not_success_and_is_bound_to_current_object(self):
        command={"id":"current","step":2,"object":"box","intent":"body_effect",
                 "endpoint_effect":{"part":"leftHand","relation":"near_surface"}}
        endpoint={"object":"box","part":"leftHand","relation":"near_surface",
                  "state":"guarded","guard_reason":"arm_clearance"}
        actual={"id":"current","step":2,"object":"box","world_status":"idle",
                "constraints_ok":True,"endpoint_result":endpoint}
        guarded=evidence(command,actual)
        self.assertEqual(guarded["intervention"],"safety_interlock")
        self.assertEqual(guarded["world"]["physical_limit"],"arm_clearance")
        self.assertEqual(guarded["credit"],"intervened")
        stale={**actual,"endpoint_result":{**endpoint,"object":"other"}}
        self.assertNotIn("physical_limit",evidence(command,stale)["world"])

    def test_guard_and_world_interruption_are_separate_observations(self):
        command={"intent":"approach"}
        body={"world_status":"path_interrupted","constraints_ok":True,
              "locomotion":{"distance_advanced_m":.12,"footfalls":2,
                            "encounter_stop":{"signal_s":.59,"stop_s":.21}}}
        result=evidence(command,body)
        self.assertEqual(result["world"],{"status":"path_interrupted","event":"route_interrupted",
                                         "signal_s":.59,"stop_delay_s":.21})
        self.assertEqual(result["body"]["travel_m"],.12)
        self.assertEqual(result["intervention"],"none_reported")
        self.assertEqual(result["credit"],"not_established")
        guarded=evidence(command,{**body,"unfamiliar_outcome":{"interlock":"lost_target"}})
        self.assertEqual(guarded["intervention"],"safety_interlock")
        self.assertEqual(guarded["credit"],"intervened")

    def test_observational_withdrawal_is_not_body_protection_or_inactivity(self):
        choice={"intent":"wait","stopped":"lamp","reason":"object_no_longer_perceived"}
        body={"world_status":"idle","constraints_ok":True}
        result=evidence(choice,body)
        self.assertEqual(result["ghost"],{"choice":"ghost_withdrew_unseen_goal","withdrawn_target":"lamp"})
        self.assertIsNone(result["body"]["travel_m"])
        self.assertEqual(result["intervention"],"none_reported")
        self.assertEqual(evidence({**choice,"intent":"protective_hold"},body)["ghost"]["choice"],"ghost_protection")

    def test_reflex_cannot_be_credited_as_self_avoidance(self):
        body={"world_status":"cart_avoided","constraints_ok":True,
              "reflex":{"source":"protective_reflex"}}
        received=evidence({"intent":"cart_avoid"},body)
        self.assertEqual(received["credit"],"intervened")
        self.assertEqual(for_ghost(body,received)["world_status"],"cart_reflex")
        self.assertEqual(body["world_status"],"cart_avoided")

    def test_outcome_survives_restart_without_teaching_assisted_success(self):
        class Purpose(BrainDouble):
            def form_purpose(self, p):
                return {"verb":"approach","target":"box","purpose":"Look closer"}
        with TemporaryDirectory() as base:
            path=Path(base)/"ghost.sqlite3"
            raw={"visible":[{"id":"box","visibility":"visible","kind":"item",
                             "distance":1.4,"brightness":.8,"route_observed":"clear"}]}
            ghost=IndependentGhost(path)
            with closing(ghost.memory):
                ghost.runtime.curiosity=.93
                ghost.runtime.sleepiness=.0
                cmd=asyncio.run(decide(ghost,Purpose(),observation(raw,0),None,"own-approach"))
                self.assertEqual(cmd["intent"],"approach")
                body={"id":cmd["id"],"step":0,"object":"box","world_status":"approached","constraints_ok":True,
                      "unfamiliar_outcome":{"interlock":"physical_barrier"},
                      "locomotion":{"distance_advanced_m":.11,"footfalls":2,"settled":True,"detail_visible":True}}
                result=accept(ghost,body,cmd)
                self.assertEqual(result["world_status"],"body_unavailable")
                self.assertIsNone(ghost.memory.trend(None,"self_approach:box","akari-room",ghost._wall))
            restored=IndependentGhost(path)
            with closing(restored.memory):
                got=restored.last_body["evidence"]
                self.assertEqual(got["world"]["status"],"approached")
                self.assertEqual(got["body"]["travel_m"],.11)
                self.assertEqual(got["credit"],"intervened")
                self.assertEqual(restored.experience.relevant(observation(raw,0)),[])
                import json
                at, room, log=restored.memory.db.execute(
                    "SELECT at_ms,room,evidence FROM independent_change WHERE id='own-approach'").fetchone()
                self.assertGreater(at,0)
                self.assertEqual(room,"akari-room")
                self.assertEqual(json.loads(log),got)
