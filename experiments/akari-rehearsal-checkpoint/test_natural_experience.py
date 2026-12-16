import sqlite3
import unittest
import numpy as np
from nerva.natural_experience import ComparedTrajectories,NaturalnessModel,reward_for_experience
from nerva.step01_role_memory import Experience

class NaturalExperienceTest(unittest.TestCase):
    def test_efficiency_cannot_win_an_unnatural_or_unsuccessful_trial(self):
        self.assertEqual(reward_for_experience(natural_probability=.1,task_progress=1,efficiency=1),(-.8,0.))
        self.assertEqual(reward_for_experience(natural_probability=None,task_progress=1,efficiency=1),(0.,0.))
        self.assertEqual(reward_for_experience(natural_probability=.92,task_progress=-.2,efficiency=1)[1],0.)
        self.assertGreater(reward_for_experience(natural_probability=.92,task_progress=1,efficiency=.8)[1],
                           reward_for_experience(natural_probability=.92,task_progress=1,efficiency=.4)[1])
    def test_learned_human_preference_is_independent_of_task_speed(self):
        model=NaturalnessModel(2,"synthetic")
        def pair(context,x,reverse=False):
            a=np.tile([.75+x,.02],(4,1));b=np.tile([0+x,1.],(4,1))
            return ComparedTrajectories(b,a,0.,context,"test_fixture") if reverse else ComparedTrajectories(a,b,1.,context,"test_fixture")
        train=[pair("learn",x,reverse=i%2) for i,x in enumerate((0,.01,.02,.03,.04,.05))]
        held=[pair("not-seen",x,reverse=i%2) for i,x in enumerate((.10,.16,.20,.26))]
        check=model.fit(train,held)
        self.assertEqual(check["held_out_accuracy"],1.)
        self.assertFalse(check["eligible"])
        self.assertIsNone(model.outcome_probability([.9,.02]))
        with self.assertRaises(ValueError):model.fit(train,train)
    def test_success_and_failure_update_beliefs_without_crossing_roles(self):
        book=Experience(sqlite3.connect(":memory:"))
        for role in ("brain","ghost","nerva"):
            for i,task,natural,eff in ((1,0.,1.,1.),(2,1.,.9,.6)):
                book.learn(role=role,id=str(i),context="ordinary room",choice=role,
                     task=task,natural=natural,efficient=eff,source="observed")
            est=book.estimate(role,"ordinary room")
            self.assertEqual(list(est),[role])
            self.assertEqual(est[role]["task"],.5)
            self.assertEqual(est[role]["efficiency"],.6)
        self.assertIn("ghost",book.ghost_focus("ordinary room"))
        self.assertEqual(book.brain_evidence("other room"),{})

    def test_better_efficiency_never_takes_the_place_of_human_naturalness(self):
        from nerva.trial_error import decide_promotion
        baseline={"terminated_early":0,"wall_contacts":0,"median_slip_m":.01,"median_forward_m":1.,
                  "median_sim_time_s":5.4,"median_velocity_m_s":.25,"goal_met":True,
                  "naturalness_mean":.82,"efficiency_mean":.5}
        fast_roll=dict(baseline,naturalness_mean=.16,efficiency_mean=.99)
        self.assertEqual(decide_promotion(baseline,fast_roll,.25),"naturalness_not_established")
        improved=dict(baseline,naturalness_mean=.82,efficiency_mean=.67)
        self.assertEqual(decide_promotion(baseline,improved,.25),"adopted")
