import unittest
import tempfile
from pathlib import Path
from nerva.outcome_evidence import gaze_readback
from nerva.open_intent import OwnIntent
from run_akari_independent import IndependentGhost, accept, decide, observation
from test_akari_independent import BrainDouble

class GazeTests(unittest.IsolatedAsyncioTestCase):
    def test_no_gaze_claim_on_guard_invalid_or_missing_readback(self):
        c={"id":"real", "step":0, "intent":"inspect", "object":"surface-3"}
        f={"id":"real", "step":0,"object":"surface-3","constraints_ok":True,"world_status":"observed",
           "head_yaw":.60,"requested_yaw":.67}
        self.assertEqual(gaze_readback(c,f,"none_reported")["yaw_error_rad"],.07)
        self.assertIsNone(gaze_readback(c,f,"safety_interlock"))
        for alter in ({"id":"stale"},{"object":"different"},{"head_yaw":None},
                      {"constraints_ok":False},{"world_status":"occluded"}):
            self.assertIsNone(gaze_readback(c,{**f,**alter},"none_reported"))
        self.assertFalse(gaze_readback(c,{**f,"head_yaw":-.6},"none_reported")["aligned"])

    async def test_same_ghost_persists_physical_angles_and_next_brain_reads_them(self):
        class B(BrainDouble):
            def form_purpose(self, packet):
                self.previous=packet.get("previous_body")
                return OwnIntent("See the observed object","look at surface-3")
        raw={"room_mobility":{"heading":0.},"visible":[{"id":"surface-3","visibility":"visible",
             "kind":"item","brightness":.8,"distance":1.}]}
        with tempfile.TemporaryDirectory() as d:
            g=IndependentGhost(Path(d)/"ghost.sqlite3")
            b=B()
            c=await decide(g,b,observation(raw,0),None,"test")
            prior=accept(g,{"id":"test","step":0,"object":"surface-3","constraints_ok":True,
                           "world_status":"observed","head_yaw":.54,"requested_yaw":.68},c)
            self.assertIs(g.last_body,prior)
            self.assertTrue(prior["head_orientation"]["aligned"])
            g.memory.close()
            g=IndependentGhost(Path(d)/"ghost.sqlite3")
            await decide(g,b,observation(raw,1),g.last_body,"second")
            self.assertEqual(b.previous["head_orientation"]["head_yaw_rad"],.54)
            g.memory.close()
