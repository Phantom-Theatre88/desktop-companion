import unittest
import numpy as np
from nerva.experiential_reasoning import infer,counterfactual_options
from nerva.motor_reasoning import solve_from_experience

class ExperientialReasoningTests(unittest.TestCase):
    def test_experiences_generate_a_new_option_and_evidence_for_the_direction(self):
        rows=[{"context":"same","id":str(i),"source":"measured","factors":{"focus":x,"caution":.4},
               "result":{"task":y,"natural":None}} for i,(x,y) in enumerate(((.2,.2),(.5,.6),(.21,.25),(.51,.7)))]
        rows.append({"context":"other","id":"other","source":"measured","factors":{"focus":.9,"caution":.4},"result":{"task":0.}})
        h=infer(rows,"same")
        self.assertEqual(h[0]["factor"],"focus")
        self.assertGreater(h[0]["difference"],0)
        self.assertEqual(h[0]["independent_pairs"],2)
        self.assertNotIn("natural",[v["outcome"] for v in h])
        x=counterfactual_options({"focus":.5,"caution":.4},{"focus":(0.,1.),"caution":(0.,1.)},rows,"same")
        self.assertGreater(x[0]["test"]["focus"],.5)
        self.assertEqual(x[0]["test"]["caution"],.4)
        self.assertTrue(all(p["not_an_observation"] for p in x))
    def test_inverse_search_constructs_new_control_not_a_replayed_input(self):
        rng=np.random.default_rng(4)
        actions=rng.uniform(-.073,.073,(80,4))
        model=np.array([[.9,0,0],[.65,.2,0],[0,.75,.3],[0,0,.75]])
        target=[.036,.018,.009]
        out=solve_from_experience([(x,x@model,1.) for x in actions],target,.075)
        self.assertIsNotNone(out)
        self.assertLess(np.linalg.norm(np.array(out["prediction"])-target),.012)
        self.assertTrue(out["effect_hypotheses"])
        self.assertTrue(all(np.linalg.norm(np.array(out["command"])-x)>.001 for x in actions))
        self.assertIsNone(solve_from_experience([(x,x@model,1.) for x in actions[:4]],target,.075))
