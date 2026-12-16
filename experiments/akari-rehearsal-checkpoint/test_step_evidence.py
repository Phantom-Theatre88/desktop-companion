import unittest

from nerva.step_evidence import step_effect

GOAL={"id":"a","step":3,"object":"","intent":"step_effect",
      "step_goal":{"count":1,"direction":"forward"}}

def frame(t, lift=0., swing=0., hip=0., support=0., support_lift=0.):
    def foot(x,z,y):
        return {"gaps":[y]*3,"ankle":[x,y,z],"toe":[x,y,z+.10]}
    return {"t":t,"hip":[0.,1.,hip],"left":foot(-.10,support,support_lift),
            "right":foot(.10,swing,lift)}

def result(trace, final, *, controller="active", guard="", identity=None):
    return {"id":"a","step":3,"object":"","constraints_ok":True,**(identity or {}),
            "step_readback":{"direction":"forward","controller":controller,"guard":guard,
                             "frames":trace,"retained":final}}

class StepReadback(unittest.TestCase):
    def setUp(self):
        self.trace=[frame(0),frame(.08,.035,.02,.01),frame(.16,.038,.055,.025),
                    frame(.24,0,.08,.05),frame(.32,0,.08,.06)]
        self.final=frame(.40,0,.08,.06)

    def effect(self, trace=None, final=None, **kwargs):
        return step_effect(GOAL,result(self.trace if trace is None else trace,final or self.final,**kwargs),"none_reported")

    def test_single_released_foot_with_stable_support_and_retained_body_move(self):
        e=self.effect()
        self.assertEqual(e["state"],"achieved")
        self.assertEqual(e["swing_foot"],"right")
        self.assertEqual(e["support_foot"],"left")
        self.assertEqual(e["floor_contact"],"geometry_only")

    def test_pelvis_glide_and_toe_only_movement_are_not_steps(self):
        trace=[frame(t,hip=.06*t,support=.07*t,swing=.07*t) for t in (0,.1,.2,.3,.4)]
        self.assertEqual(self.effect(trace)["reason"],"not_exactly_one_release_and_landing")
        trace=self.trace[:]
        for f in trace[1:3]:f["right"]["gaps"]=[0.,.035,.035]
        self.assertEqual(self.effect(trace)["state"],"not_achieved")

    def test_reset_pose_and_dragging_support_are_not_steps(self):
        self.assertEqual(self.effect(final=frame(.4))["reason"],"requested_progress_not_retained")
        trace=self.trace[:]
        trace[2]=frame(.16,.038,.055,.025,support=.04)
        self.assertEqual(self.effect(trace)["reason"],"support_slipped_or_released")

    def test_old_unobserved_blocked_or_no_controller(self):
        self.assertIsNone(self.effect(identity={"step":4}))
        self.assertEqual(self.effect([])["reason"],"missing_floor_samples")
        self.assertEqual(self.effect(controller="unavailable")["reason"],"no_continuous_step_controller")
        self.assertEqual(self.effect(guard="body_protection")["state"],"blocked")

    def test_opposite_travel_or_multiple_footfalls_do_not_satisfy_one_step(self):
        trace=self.trace+[frame(.40,.04,.10,.065),frame(.48,.03,.12,.07),frame(.56,0,.14,.09)]
        self.assertEqual(self.effect(trace,frame(.64,0,.14,.09))["reason"],"not_exactly_one_release_and_landing")
        final=frame(.40,0,.08,-.06)
        self.assertEqual(self.effect(final=final)["reason"],"requested_progress_not_retained")
