import random
import sqlite3
import unittest
from nerva.whole_body import WholeBody,support_receipt

class StanceConditionTest(unittest.TestCase):
    def test_opposite_measured_effects_do_not_cancel_between_stances(self):
        with sqlite3.connect(":memory:") as db:
            model=WholeBody(db,random.Random(7))
            left=[-.09,-.8,0,0,1,.09,-.79,0,.024,0]
            right=[-.09,-.79,0,.024,0,.09,-.8,0,0,1]
            unseen=[0,-1.,-.30,.1,0,0,-1.,-.30,.1,0]
            command=[0.]*14
            command[8]=.055
            for i in range(14):
                for label,state,effect in (("l",left,.03),("r",right,-.03)):
                    r=model.observe(f"{label}{i}",command,{"input_count":14,"intervened":False,
                        "displacement_m":[effect]+[0.]*14,"root_delta_m":[0.]*3,"support_pivot_count":1,
                        "support_pivot_drift_m":.005,"persisted_position":False,
                        "start_stance":state,"end_stance":state,"anchor_drift_per_foot_m":{}},True)
                    self.assertTrue(r["saved"])
            self.assertGreater(model.prediction(command,left)[0],.02)
            self.assertLess(model.prediction(command,right)[0],-.02)
            self.assertIsNone(model.prediction(command,unseen))
            self.assertIsNone(model.prediction(command))

    def test_geometric_candidate_does_not_claim_load_or_foot_sliding(self):
        a=[-.09,-.8,0,0,1,.09,-.79,0,.024,0]
        b=[-.09,-.8,0,0,1,.09,-.8,0,0,1]
        stable=support_receipt(a,b,{"left":.005})
        slide=support_receipt(a,b,{"left":.019})
        self.assertTrue(stable["support_change_candidate"])
        self.assertEqual(stable["stationary_support"],["left"])
        self.assertFalse(stable["load_transfer_confirmed"])
        self.assertTrue(slide["slide_or_unverified"])
        self.assertFalse(slide["support_change_candidate"])
