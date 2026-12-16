import asyncio
import os
from pathlib import Path
import tempfile
import unittest

from nerva.open_intent import OwnIntent, _decode, bind
from nerva.outcome_evidence import endpoint_effect
from run_akari_independent import observation, run
from test_akari_independent import BrainDouble


class SurfaceEffect(unittest.TestCase):
    def test_effect_is_literal_and_exact_target_must_be_visible(self):
        fields={"part":"leftHand","target":"box","relation":"near_surface"}
        candidate=_decode({"purpose":"Feel how far I can reach","method":None,"effect":fields},embodied=True)
        self.assertIsNone(bind(candidate,[{"id":"other","visibility":"visible"}],True)[0])
        self.assertIsNone(bind(candidate,[{"id":"box","visibility":"visible","kind":"person"}],True)[0])
        compound=_decode({"purpose":"Try something","method":"Wait","effect":fields},embodied=True)
        self.assertEqual(bind(compound,[{"id":"box","visibility":"visible"}],True),(None,"method_not_supported"))
        self.assertEqual(compound.receipt("method_not_supported")["method"],"Wait")
        frame,_=bind(candidate,[{"id":"box","visibility":"visible"}],True)
        self.assertEqual(frame["endpoint_effect"],{"part":"leftHand","relation":"near_surface"})
        frame.update(id="test",step=3)
        receipt={"id":"test","step":3,"object":"box","constraints_ok":True,
                 "endpoint_result":{"part":"leftHand","object":"other","relation":"near_surface",
                                    "state":"near_surface","gap_before_m":.02,"gap_after_m":.002}}
        self.assertEqual(endpoint_effect(frame,receipt,"none_reported")["state"],"unconfirmed")
        receipt["endpoint_result"]["object"]="box"
        self.assertEqual(endpoint_effect(frame,receipt,"none_reported")["state"],"achieved")
        receipt["endpoint_result"]["gap_after_m"]=-.001
        self.assertEqual(endpoint_effect(frame,receipt,"none_reported")["state"],"unconfirmed")

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires local Godot")
    def test_real_room_surface_effect_returns_to_same_brain_cycle(self):
        class InputFixture(BrainDouble):
            calls=[]
            outcome=None
            def form_purpose(self, packet):
                if len(self.calls)==1:
                    observed=next(x for x in packet["visible"] if x["id"]=="item_a")
                    return OwnIntent("See how close my hand can come",None,
                        effect={"part":"leftHand","target":observed["id"],"relation":"near_surface"})
                type(self).outcome=packet.get("previous_body",{}).get("intent_effect")
                return OwnIntent("Consider the result","Wait")
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(asyncio.run(run(Path(t),os.environ["AKARI_TEST_GODOT"],True,2,InputFixture)),2)
        result=InputFixture.outcome
        self.assertIsNotNone(result)
        print("BODY_RETURN",result,flush=True)
        self.assertEqual(result["target"],"item_a")
        self.assertEqual(result["state"],"not_achieved")
        self.assertEqual(result["meaning"],"fingertip_proxy_distance_only")


class OpposingSurfaceEffect(unittest.TestCase):
    def test_current_evidence_is_separate_from_recent_and_rejects_inconsistent_counts(self):
        stamp={"current_face_count":1,"recent_face_count":2,"opposed_current":False,"opposed_recent":True}
        items=[{"id":"same","visibility":"visible","surface_observation":stamp},
               {"id":"gone","visibility":"past","surface_observation":stamp},
               {"id":"invalid","visibility":"visible","surface_observation":{**stamp,"opposed_current":True}}]
        result=observation({"visible":items},1)["visible"]
        self.assertEqual(result,[{"id":"same","visibility":"visible","surface_observation":stamp},
                                 {"id":"invalid","visibility":"visible"}])

    def test_report_never_interprets_near_as_contact_or_holding(self):
        relation="near_opposing_surfaces"
        choice=OwnIntent("Check clearance",None,
                         effect={"part":"leftHand","target":"box","relation":relation})
        command,_=bind(choice,[{"id":"box","visibility":"visible"}],True)
        command.update(id="same",step=5)
        data={"part":"leftHand","object":"box","relation":relation,"state":"measured",
              "endpoints":{"thumb":{"before_m":.01,"after_m":.001},
                           "index":{"before_m":.014,"after_m":.0015}}}
        actual={"id":"same","step":5,"object":"box","constraints_ok":True,"endpoint_result":data}
        receipt=endpoint_effect(command,actual,"none_reported")
        self.assertEqual(receipt["meaning"],"two_fingertip_proxy_distances_only")
        self.assertEqual(receipt["state"],"achieved")
        data["endpoints"]["thumb"]["after_m"]=.02
        self.assertEqual(endpoint_effect(command,actual,"none_reported")["state"],"unconfirmed")
        self.assertIsNone(endpoint_effect(command,{**actual,"id":"stale"},"none_reported"))

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires local Godot")
    def test_real_eye_cannot_see_through_box_and_same_ghost_gets_refusal(self):
        class InputFixture(BrainDouble):
            calls=[]
            outcome=None
            sight=None
            def form_purpose(self, packet):
                if len(self.calls)==1:
                    item=next(x for x in packet["visible"] if x["id"]=="item_a")
                    type(self).sight=item["surface_observation"]
                    return OwnIntent("Check clearance at the observed item",None,
                        effect={"part":"leftHand","target":item["id"],"relation":"near_opposing_surfaces"})
                type(self).outcome=packet.get("previous_body",{}).get("intent_effect")
                return OwnIntent("Consider what I saw","Wait")
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(asyncio.run(run(Path(t),os.environ["AKARI_TEST_GODOT"],True,2,InputFixture)),2)
        receipt=InputFixture.outcome
        print("OPPOSING_BODY_RETURN",receipt,flush=True)
        self.assertEqual(receipt["target"],"item_a")
        self.assertEqual(receipt["reason"],"opposing_faces_not_available")
        self.assertGreaterEqual(receipt["observed_face_count"],1)
        self.assertGreaterEqual(InputFixture.sight["current_face_count"],1)
        self.assertFalse(InputFixture.sight["opposed_current"])
        self.assertEqual(receipt["state"],"not_achieved")
