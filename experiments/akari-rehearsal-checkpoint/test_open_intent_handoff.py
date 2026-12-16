import json
from pathlib import Path
import tempfile
import unittest

from run_akari_independent import IndependentGhost, accept, decide, observation
from brain_thought_local import BrainEngine, InvalidBrainReview
from nerva.ollama_local import schema_for
from nerva.open_intent import GRAMMAR, OwnIntent, bind, formulate


class Brain:
    priority="continue_task"
    def review(self,*_args):
        return {"priority":self.priority,"summary":"guard only"}
    def __init__(self, method):
        self.method=method
        self.calls=[]
    def request(self, path, data, timeout):
        self.calls.append(data)
        return {"content":json.dumps({"purpose":"To understand my room.", "method":self.method})}


class HandoffTest(unittest.IsolatedAsyncioTestCase):
    def room(self, n, *, active=True):
        return observation({"visible":[{"id":"surface-3","visibility":"visible","kind":"item",
                            "meaning_unknown":True,"distance":.8,"brightness":.8}],
                            "room_mobility":{"heading":0}, "own_body_sense":{"motor_available":active,
                                "left_hand_relative_to_shoulder_m":[0,0,0],
                                "left_forearm_relative_angles_rad":[0,0,0],"pelvis_local_m":[0,0,0]}},n)

    async def test_unbound_plan_not_replaced_or_learned_as_observation(self):
        with tempfile.TemporaryDirectory() as d:
            ghost=IndependentGhost(Path(d)/"ghost.sqlite3")
            brain=Brain("I will sit on surface-3 and look around")
            first=await decide(ghost,brain,self.room(0),None,"first")
            self.assertEqual(len(brain.calls),1)
            self.assertTrue(brain.calls[0]["prompt"].startswith("<start_of_turn>user\n"))
            self.assertTrue(brain.calls[0]["prompt"].endswith("<end_of_turn>\n<start_of_turn>model\n"))
            self.assertNotIn("Available purposes",brain.calls[0]["prompt"])
            self.assertEqual(first["choice_source"],"nerva_handoff")
            self.assertEqual(first["object"],"")
            frame={"id":"first","step":0,"object":"","constraints_ok":True,"world_status":"idle"}
            receipt=accept(ghost,frame,first)
            self.assertIsNone(receipt["verb"])
            self.assertEqual(receipt["world_status"],"method_not_supported")
            self.assertEqual(receipt["intent_handoff"]["method"],brain.method)
            self.assertFalse(receipt["intent_handoff"]["issued_body_intent"])
            self.assertEqual(ghost.last_body,receipt)
            self.assertIsNone(ghost.focus)
            brain.method="change my viewpoint"
            next_command=await decide(ghost,brain,self.room(1),receipt,"second")
            self.assertEqual(len(brain.calls),2)
            self.assertIn("method_not_supported",brain.calls[-1]["prompt"])
            self.assertEqual(next_command["intent"],"change_view")
            self.assertEqual(next_command["object"],"")
            next_receipt=accept(ghost,{"id":"second","step":1,"object":"","constraints_ok":True,
                                      "world_status":"viewpoint_unavailable"},next_command)
            self.assertEqual(next_receipt["viewpoint"]["status"],"no_confirmed_position_change")
            self.assertEqual(next_receipt["intent_handoff"]["character_frame"],"viewpoint_unavailable")
            ghost.memory.close()

    async def test_invalid_priority_holds_only_one_frame_and_recovers(self):
        class Model(Brain):
            def __init__(self):
                super().__init__("change my viewpoint")
                self.reviews=0
            def review(self,*args):
                self.reviews+=1
                if self.reviews==1:
                    raise InvalidBrainReview("malformed priority")
                return super().review(*args)
        with tempfile.TemporaryDirectory() as d:
            ghost=IndependentGhost(Path(d)/"ghost.sqlite3")
            self.addCleanup(ghost.memory.close)
            brain=Model()
            cmd=await decide(ghost,brain,self.room(0),None,"one")
            self.assertFalse(brain.calls)
            self.assertEqual(cmd["intent_handoff"]["state"],"brain_review_unavailable")
            prior=accept(ghost,{"id":"one","step":0,"object":"","constraints_ok":True,
                                "world_status":"idle"},cmd)
            self.assertIsNone(prior["verb"])
            self.assertFalse(prior["intent_handoff"]["issued_body_intent"])
            retry=await decide(ghost,brain,self.room(1),prior,"two")
            self.assertEqual(retry["intent"],"change_view")
            self.assertEqual(len(brain.calls),1)

    def test_diagnostic_summary_is_not_validated_as_priority(self):
        with tempfile.TemporaryDirectory() as d:
            engine=BrainEngine(Path(d)/"ignored.log")
            engine.engine_label="fake"
            for summary in ("", "x"*211):
                engine.request=lambda *a,**k: {"content":json.dumps(
                    {"summary":summary,"priority":"continue_task"})}
                observed=engine.review({},{"path":"occupied"},{})
                self.assertEqual(observed["priority"],"human_safety")
                self.assertEqual(observed["summary"],"Review summary unavailable.")
            engine.request=lambda *a,**k: {"content":'{"summary":"ok","priority":null}'}
            with self.assertRaises(InvalidBrainReview):
                engine.review({},{"path":"unknown"},{})

    async def test_voluntary_pause_not_overridden_by_curiosity(self):
        with tempfile.TemporaryDirectory() as d:
            ghost=IndependentGhost(Path(d)/"ghost.sqlite3")
            command=await decide(ghost,Brain("I will remain still"),self.room(0),None,"choose-pause")
            self.assertEqual(command["intent"],"wait")
            self.assertEqual(command["intent_handoff"]["state"],"dispatched")
            self.assertEqual(command["choice_source"],"brain_ghost")
            self.assertIsNone(ghost.focus)
            ghost.memory.close()

    async def test_human_safety_prevents_new_body_intent(self):
        class Guarded(Brain):
            priority="human_safety"
        with tempfile.TemporaryDirectory() as d:
            ghost=IndependentGhost(Path(d)/"ghost.sqlite3")
            command=await decide(ghost,Guarded("change my viewpoint"),self.room(0),None,"held")
            self.assertEqual(command["intent"],"wait")
            self.assertEqual(command["intent_handoff"]["state"],"human_safety_hold")
            ghost.memory.close()

    async def test_unexecuted_feedback_names_evidence_and_never_lends_authority(self):
        class Model(Brain):
            def request(self,path,data,timeout):
                self.calls.append(data)
                return {"content":json.dumps({"purpose":"See what I can learn from this surface.",
                    "method":"I will sit on surface-3.", "effect":
                    {"part":"surface-3","target":"surface-3","relation":"sit"}})}
        with tempfile.TemporaryDirectory() as d:
            ghost=IndependentGhost(Path(d)/"ghost.sqlite3")
            self.addCleanup(ghost.memory.close)
            brain=Model(None)
            seen=self.room(0)
            seen["visible"][0]["kind"]="surface"
            command=await decide(ghost,brain,seen,None,"reject")
            prior=accept(ghost,{"id":"reject","step":0,"object":"","constraints_ok":True,
                                  "world_status":"idle"},command)
            evidence=prior["intent_handoff"]["block_evidence"]
            self.assertTrue(evidence["currently_seen"])
            self.assertEqual(evidence["bearing_weight"],"not_measured")
            self.assertIn("object_id_used_as_own_body_part",evidence["faults"])
            self.assertFalse(evidence["attempted"])
            self.assertIsNone(prior["verb"])
            reopened=IndependentGhost(Path(d)/"ghost.sqlite3")
            self.addCleanup(reopened.memory.close)
            command=await decide(reopened,brain,self.room(1),reopened.last_body,"decide")
            self.assertIn("previous_unexecuted_intention",brain.calls[-1]["prompt"])
            self.assertIn("bearing_weight",brain.calls[-1]["prompt"])
            self.assertEqual(command["object"],"")
            self.assertEqual(command["choice_source"],"nerva_handoff")

    def test_external_request_is_not_reintroduced_as_self_intention(self):
        brain=Brain(None)
        prior={"world_status":"method_not_supported","intent_handoff":{
            "kim_request":"private previous request","method":"old translation",
            "block_evidence":{"room":"room-a","attempted":False,"faults":["method_not_supported"]}}}
        formulate(brain,{"previous_body":prior,"place":"room-a"})
        prompt=brain.calls[-1]["prompt"]
        self.assertIn("previous_unexecuted_intention",prompt)
        self.assertNotIn("private previous request",prompt)
        self.assertNotIn("old translation",prompt)

    def test_eyes_never_turn_into_head_motion_or_claim_unmeasured_sight(self):
        from nerva.outcome_evidence import inspection_effect, gaze_readback
        intent=OwnIntent("I want to see a surface.","I will move my eyes to surface-3")
        visible=self.room(0)["visible"]
        self.assertEqual(bind(intent,visible,True),(None,"method_not_supported"))
        action,state=bind(intent,visible,True,eye_ready=True)
        self.assertEqual((action["gaze_mode"],action["object"],state),("ocular","surface-3","dispatched"))
        command={**action,"id":"eyes","step":0}
        frame={"id":"eyes","step":0,"object":"surface-3","constraints_ok":True,
               "world_status":"not_aligned","head_yaw":0.,"requested_yaw":0.}
        self.assertIsNone(gaze_readback(command,frame,"none_reported"))
        self.assertEqual(inspection_effect(command,frame,"none_reported")["state"],"unconfirmed")
        frame["ocular_readback"]={"leftEye":{"error_rad":.25,"deflection_rad":.35},
                                  "rightEye":{"error_rad":.23,"deflection_rad":.35}}
        effect=inspection_effect(command,frame,"none_reported")
        self.assertEqual((effect["state"],effect["reason"]),("not_achieved","ocular_range"))
        self.assertEqual(effect["eyes"]["leftEye"]["deflection_rad"],.35)

    @unittest.skipUnless(__import__("os").environ.get("AKARI_TEST_GODOT")
                         and (Path(__file__).parent/"room"/"room.glb").is_file(),
                         "requires local Godot and the private room fixture")
    async def test_original_room_does_not_replace_fixation_with_head_turn(self):
        import os
        from run_akari_independent import run
        from test_akari_independent import BrainDouble
        class Aim(BrainDouble):
            calls=[]
            outcome=None
            seen_history=None
            views=[]
            floor_scenes=[]
            appraisals=[]
            def form_purpose(self,packet):
                type(self).appraisals.append((packet["felt_surface_appraisal"],packet["heart"]))
                type(self).floor_scenes.append(packet.get("current_scene_evidence",{}))
                type(self).views.append({x["id"]:x.get("visual_offset_rad") for x in packet["visible"]})
                previous=packet.get("previous_body")
                if len(self.calls)<=1 and previous is None:
                    target=next(x["id"] for x in packet["visible"] if x["id"]=="surface-3")
                    return OwnIntent("See the observed surface.","I will move my eyes to "+target)
                if previous.get("intent_effect"):
                    type(self).outcome=previous["intent_effect"]
                type(self).seen_history=packet["measured_body_history"]
                return OwnIntent("Consider the result","Wait")
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            self.assertEqual(await run(root,os.environ["AKARI_TEST_GODOT"],True,3,Aim,original_room=True),3)
            self.assertEqual(Aim.seen_history[0]["origin"],"past_own_body_measurement")
            ghost=IndependentGhost(root/"ghost.sqlite3")
            try:
                target=Aim.outcome["target"]
                seen={"place":"akari-bedroom-v01","visible":[{"id":target,"visibility":"visible"}]}
                self.assertEqual(ghost.measured_body_history(seen),Aim.seen_history)
                self.assertEqual(ghost.measured_body_history({**seen,"place":"other-room"}),[])
                self.assertEqual(ghost.measured_body_history({**seen,"visible":[]}),[])
                self.assertEqual(ghost.last_body["verb"],"wait")
                brain=Brain("Wait")
                formulate(brain,{"place":seen["place"],"measured_body_history":ghost.measured_body_history(seen)})
                self.assertIn("ocular_range",brain.calls[0]["prompt"])
            finally:
                ghost.memory.close()
        effect=Aim.outcome
        print("OCULAR_RETURN",effect,flush=True)
        before,after=(view["surface-3"] for view in Aim.views[:2])
        print("OCULAR_VIEW_CHANGE",before,after,flush=True)
        self.assertGreater(before-after,.15,
                           "next Brain observation should put the same surface closer to the actual gaze")
        first_appraisal,first_heart=Aim.appraisals[0]
        self.assertTrue(first_appraisal)
        self.assertEqual({x["appraisal"] for x in first_appraisal},{"newly_noticed"})
        self.assertGreater(first_heart["curiosity"],.65)
        self.assertNotIn("newly_noticed",{x["appraisal"] for x in Aim.appraisals[1][0]})
        print("LIVE_SURFACE_APPRAISAL",first_appraisal,first_heart["curiosity"],flush=True)
        initial=Aim.floor_scenes[0]
        states={cell["state"] for cell in initial["sampled_floor"]}
        print("ORIGINAL_FLOOR_SIGHT", sorted(states), flush=True)
        self.assertEqual(states,{"visible_floor","occluded","outside_view","unobserved"})
        self.assertTrue(all("occluder_m" not in c for c in initial["sampled_floor"]
                            if c["state"] in {"outside_view","unobserved"}))
        self.assertNotEqual(initial["sampled_floor"],Aim.floor_scenes[1]["sampled_floor"])
        self.assertTrue(initial["perception_limits"]["floor_is_not_route_clearance"])
        self.assertNotIn("route",initial)
        self.assertEqual(effect["target"],"surface-3")
        self.assertGreater(effect["eyes"]["leftEye"]["deflection_rad"],.01)
        self.assertIn(effect["state"],("achieved","not_achieved"))

    def test_literal_orientation_keeps_target_and_never_substitutes(self):
        brain=lambda m: OwnIntent("I want to look.",m)
        visible=self.room(0)["visible"]
        act,state=bind(brain("I will turn my head towards surface-3."),visible,True)
        self.assertEqual((state,act["intent"],act["object"]),("dispatched","inspect","surface-3"))
        self.assertEqual(bind(brain("turn my head towards surface-8"),visible,True),(None,"target_not_observed"))
        self.assertEqual(bind(brain("turn my head towards surface-3"),visible,False),(None,"body_not_available"))
        self.assertEqual(bind(brain("turn my head towards surface-3 after sitting"),visible,True),(None,"method_not_supported"))

    def test_does_not_guess_target_or_body_readiness(self):
        method=lambda s: OwnIntent("I want to know.",s)
        visible=self.room(0)["visible"]
        self.assertEqual(bind(method("inspect surface-3"),visible,True)[0]["object"],"surface-3")
        self.assertEqual(bind(method("inspect surface-6"),visible,True),(None,"target_not_observed"))
        self.assertEqual(bind(method("move to get a different view"),visible,False),(None,"body_not_available"))
        for text in ("don't inspect surface-3","inspect surface-3 after sitting", "listen to the wind"):
            self.assertEqual(bind(method(text),visible,True),(None,"method_not_supported"))
        self.assertEqual(bind(OwnIntent("rest",None),visible,True),(None,"no_method_chosen"))
        self.assertEqual(bind(method("move"),visible,True),(None,"effect_unspecified"))
        self.assertIn("No action was attempted.",method("move").receipt("effect_unspecified")["limitation"])
        self.assertNotIn("enum",schema_for(GRAMMAR)["properties"]["method"])
