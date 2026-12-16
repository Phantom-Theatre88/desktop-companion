
import unittest
from nerva.outcome_evidence import hand_contact_readback

class HandSurfaceEvidence(unittest.TestCase):
    def test_geometry_never_implies_grasp_or_force(self):
        command={"id":"test","step":1,"object":"","intent":"body_effect","endpoint_effect":{"part":"leftHand"}}
        sample={"object":"visible-case","part":"leftIndexTipProxy","gap_m":.021,
                "state":"grasped","force_n":15}
        seen={"visible":[{"id":"visible-case","visibility":"visible"}]}
        body={**command,"constraints_ok":True,"hand_contact_samples":[sample]}
        result=hand_contact_readback(command,body,seen,"none_reported")
        self.assertEqual(result[0]["state"],"separated")
        self.assertIsNone(result[0]["force_n"])
        self.assertEqual(hand_contact_readback(command,{**body,"step":2},seen,"none_reported"),[])
        self.assertEqual(hand_contact_readback(command,body,{"visible":[]},"none_reported"),[])
        self.assertEqual(hand_contact_readback(command,body,seen,"safety_interlock"),[])


    def test_actual_avatar_fingertip_sees_surface_distance_without_claiming_touch(self):
        import asyncio
        from pathlib import Path
        import tempfile
        import os
        from nerva.open_intent import OwnIntent
        from run_akari_independent import run
        from test_akari_independent import BrainDouble
        if not os.environ.get("AKARI_TEST_GODOT"):
            self.skipTest("requires Godot")
        class BodyInput(BrainDouble):
            calls=[]
            def form_purpose(self,p):
                if len(self.calls)==1:
                    return OwnIntent("Feel what my hand can move", "Move my left hand slightly forward")
                surfaces=p.get("previous_body",{}).get("hand_surface_evidence",[])
                assert surfaces, "no geometry from the real finger bones"
                assert all(s["force_n"] is None and s["part"]=="leftIndexTipProxy" for s in surfaces)
                assert any(s["state"]=="separated" for s in surfaces)
                return OwnIntent("I have finished checking", "Wait")
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(asyncio.run(run(Path(tmp),os.environ["AKARI_TEST_GODOT"],True,2,BodyInput)),2)

