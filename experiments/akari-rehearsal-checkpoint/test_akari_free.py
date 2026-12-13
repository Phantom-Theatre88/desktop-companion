import sqlite3
import unittest
from unittest.mock import patch

from run_akari_independent import observation
from nerva.free_practice import FreePractice, FreeCadence

def scene(place='workroom'):
    return observation({'place':place,'free_body':{'heading':0.0},'visible':[
        {'id':'listener','kind':'person','visibility':'visible','relative_m':[0.,1.,2.]},
        {'id':'box','kind':'obstacle','visibility':'visible','relative_m':[0.,.5,.59],
         'suggested_action':'step_right'}
    ]},0)

class Learned(unittest.TestCase):
    def test_measured_block_and_feedback_change_own_choice_without_route_hint(self):
        db=sqlite3.connect(':memory:')
        self.addCleanup(db.close)
        command={'intent':'approach','object':'listener'}
        policy=FreePractice(db)
        start=scene()
        self.assertNotIn('suggested_action',start['visible'][1])
        with patch('random.choice',side_effect=lambda xs:xs[0]):
            direct=policy.choose(start,command)
            self.assertEqual(direct['turn'],0.)
            self.assertTrue(policy.remember('trial-1',direct,{'result':'blocked','progress':.01}))
            diagonal=policy.choose(scene('a different room'),command)
            self.assertNotEqual(diagonal['turn'],0.)
            self.assertTrue(policy.remember('trial-2',diagonal,{'result':'stepped','progress':.14}))
            self.assertTrue(policy.critique('trial-2'))
            self.assertFalse(policy.critique('trial-2'))
            self.assertFalse(policy.critique('not-a-take'))
            revised=policy.choose(start,command)
            self.assertNotEqual(diagonal['choice'],revised['choice'])
        self.assertIsNone(policy.choose(start,{'intent':'wait','object':''}))



class Cadence(unittest.TestCase):
    def test_four_repeated_waits_change_the_world_not_the_choice(self):
        cadence=FreeCadence()
        for _ in range(3):
            self.assertFalse(cadence.observe('wait','idle')['change'])
        self.assertTrue(cadence.observe('wait','idle')['change'])
        self.assertFalse(cadence.observe('wait','idle')['change'])

    def test_rest_does_not_advance_stage_and_action_breaks_wait_streak(self):
        cadence=FreeCadence()
        for _ in range(20):
            result=cadence.observe('sleep','idle')
            self.assertFalse(result['change'])
            self.assertGreater(result['rest_ms'],0)
        for _ in range(3):cadence.observe('wait','idle')
        self.assertFalse(cadence.observe('inspect','observed')['change'])
        self.assertFalse(cadence.observe('wait','idle')['change'])
