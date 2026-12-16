import math
import os
import random
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from run_akari_independent import IndependentGhost, accept, run
from nerva.whole_body import WholeBody, AXES, EFFECTS
from test_akari_independent import BrainDouble

class WholeBodyTest(unittest.IsolatedAsyncioTestCase):
    def test_protected_moves_do_not_enter_experience(self):
        with TemporaryDirectory() as temp:
            ghost=IndependentGhost(Path(temp)/"ghost.sqlite3")
            with closing(ghost.memory):
                record=ghost.whole.observe("test",[.05]*AXES,{'intervened':True,'input_count':AXES},True)
                self.assertTrue(record['intervened'])
                self.assertEqual(ghost.whole.count(),0)

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(),
                         "requires real Godot and avatar")
    async def test_whole_body_experience_changes_motor_output(self):
        class BodyCuriosity(BrainDouble):
            def form_purpose(self,packet):
                assert packet['estimated_support']['floor_proxy']
                assert packet['estimated_support']['force_or_pressure'] is None
                return {'verb':'sense_body','target':'','purpose':'Understand what my body does'}
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            measurements=[]
            original=WholeBody.__init__
            rng=random.Random(210156)
            def init(self,db):
                original(self,db,rng)
            def collect(g,b,c):
                result=accept(g,b,c)
                if c['intent']=='sense_body':
                    measurements.append(result.get('whole_body_experience'))
                return result
            with patch("run_akari_independent.accept",collect),patch.object(WholeBody,"__init__",init):
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,26,BodyCuriosity),26)
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,6,BodyCuriosity,motor_mode='frozen'),6)
            valid=[x for x in measurements[:26] if x and not x["intervened"]]
            directed=[x for x in valid if x["internal_goal_m"]]
            held=[x for x in measurements[26:] if x and x.get("prediction_m")]
            moved=[max(abs(x["observed_m"][i]) for x in valid) for i in range(EFFECTS)] if valid else []
            print("WHOLE_EVIDENCE",len(valid),len(directed),len(held),moved,flush=True)
            self.assertGreaterEqual(len(valid),14)
            self.assertGreaterEqual(len(directed),1)
            self.assertGreaterEqual(len(held),4)
            shifts=[math.hypot(*x["support_geometry"]["root_delta_m"]) for x in valid
                    if x.get("support_geometry")]
            drifts=[x["support_geometry"]["support_pivot_drift_m"] for x in valid if x.get("support_geometry")]
            print("ANCHOR_MEASURED",len(shifts),max(shifts,default=0.),max(drifts,default=0.),flush=True)
            self.assertGreater(max(shifts,default=0.),.007)
            self.assertLessEqual(max(drifts,default=0.),.034)
            self.assertTrue(all(x["support_geometry"]["persisted_position"] is False for x in valid))
            self.assertTrue(all(x["support_geometry"]["measured_stance_conditioning"] for x in valid))
            self.assertTrue(all(not x["support_geometry"]["load_transfer_confirmed"] for x in valid))
            self.assertTrue(any(v>.002 for v in moved[3:6]))
            self.assertTrue(any(v>.002 for v in moved[6:9]))
            self.assertTrue(any(v>.002 for v in moved[9:12]))
            self.assertTrue(any(v>.002 for v in moved[12:15]))
            self.assertLess(sum(math.dist(x["prediction_m"],x["observed_m"]) for x in held),
                            sum(math.hypot(*x["observed_m"]) for x in held))
            self.assertTrue(all(not x["saved"] for x in held))

