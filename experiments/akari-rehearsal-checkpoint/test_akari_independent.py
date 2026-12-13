"""No model weights or KURA process: local boundary verification."""
import asyncio
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from run_akari_independent import IndependentGhost, accept, decide, observation, run

class BrainDouble:
    """Only replaces inference. Keeps an exact record of what the Brain received."""
    calls = []
    priority = "continue_task"
    def __init__(self, _log=None): pass
    def __enter__(self): return self
    def __exit__(self, *exc): pass
    def form_purpose(self, packet): return None
    def review(self, _seen, context, _original):
        self.calls.append(context["autonomous_observation"])
        return {"priority": self.priority, "summary": "test double; no motor command"}

class Contract(unittest.TestCase):
    def test_ghost_chooses_grounded_target_and_never_accepts_unmatched_feedback(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ghost.sqlite3'
            g=IndependentGhost(path)
            g.runtime.curiosity=.92
            g.runtime.sleepiness=.02
            raw={'goal':'unseen', 'visible':[{'id':'odd-lamp','visibility':'visible','kind':'item',
                   'distance':1.3,'brightness':.9,'meaning_unknown':True,'suggested_action':'walk'}]}
            seen=observation(raw,0)
            self.assertNotIn('goal',seen)
            self.assertNotIn('suggested_action',seen['visible'][0])
            d=asyncio.run(decide(g,BrainDouble(),seen,None,'take-1'))
            self.assertEqual((d['intent'],d['object']), ('inspect','odd-lamp'))
            result={'id':'take-1','step':0,'object':'odd-lamp','constraints_ok':True,'world_status':'observed'}
            with self.assertRaises(RuntimeError):accept(g,{**result,'id':'stale'},d)
            accept(g,result,d)
            g.memory.close()
            restored=IndependentGhost(path)
            try:
                self.assertIsNotNone(restored.resume_gap)
                self.assertIsNone(restored.pending)
                self.assertIsNotNone(restored.memory.trend(None,'self_goal_outcome:odd-lamp','akari-room',restored._wall))
            finally:restored.memory.close()

    def test_purpose_comes_from_brain_and_prior_outcome_changes_next_choice(self):
        class SelfBrain(BrainDouble):
            def form_purpose(self,p):
                if (p['previous_body'] or {}).get('world_status')=='path_interrupted':
                    return {'verb':'inspect','target':'new-card','purpose':'Check its markings from here'}
                return {'verb':'approach','target':'new-card','purpose':'Find out what this is'}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ghost.sqlite3'
            raw={'visible':[{'id':'new-card','visibility':'visible','kind':'item','distance':1.2,
                 'brightness':.8,'meaning_unknown':True,'route_observed':'clear'}]}
            g=IndependentGhost(path)
            g.runtime.curiosity=.90
            g.runtime.sleepiness=.0
            d=asyncio.run(decide(g,SelfBrain(),observation(raw,0),None,'attempt1'))
            self.assertEqual((d['intent'],d['choice_source'],d['purpose']),
                             ('approach','brain_ghost','Find out what this is'))
            accept(g,{'id':'attempt1','step':0,'object':'new-card','world_status':'path_interrupted',
                      'constraints_ok':True,'locomotion':{'distance_advanced_m':.11,'detail_visible':False}},d)
            g.memory.close()
            g=IndependentGhost(path)
            try:
                self.assertEqual(g.last_body['world_status'],'path_interrupted')
                after=asyncio.run(decide(g,SelfBrain(),observation(raw,0),g.last_body,'attempt2'))
                self.assertEqual(after['intent'],'inspect')
                self.assertNotEqual(after['id'],d['id'])
            finally:g.memory.close()

    @unittest.skipUnless(os.environ.get('AKARI_TEST_GODOT') and
         (Path(__file__).parent/'assets'/'pixiv-baseline.vrm').is_file(),'requires local Godot and verified public avatar')
    def test_godot_adapter_two_starts_same_ghost_without_director(self):
        class LiveTestBrain(BrainDouble):
            def form_purpose(self,p):
                thing=next((o for o in p['visible'] if o.get('route_observed')=='clear'),None)
                if not thing:return None
                return {'verb':'approach','target':thing['id'],'purpose':'Read a visible object at a useful distance'}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            BrainDouble.calls.clear()
            self.assertEqual(asyncio.run(run(folder,os.environ['AKARI_TEST_GODOT'],True,3,LiveTestBrain)),3)
            self.assertEqual(BrainDouble.calls[1]['previous_body']['world_status'],'approached')
            self.assertEqual(BrainDouble.calls[1]['previous_body']['choice_source'],'brain_ghost')
            self.assertEqual(asyncio.run(run(folder,os.environ['AKARI_TEST_GODOT'],True,2,LiveTestBrain)),2)
            with sqlite3.connect(folder/'ghost.sqlite3') as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM clock_checkpoint').fetchone()[0],1)
            self.assertEqual(len(BrainDouble.calls),5)
            self.assertIsNotNone(BrainDouble.calls[3]['previous_body'])
            for call in BrainDouble.calls:
                ids={o['id'] for o in call['visible']}
                self.assertTrue(ids.issubset({'paper','lamp','fixture_label'}),ids)
            self.assertFalse(any(folder.rglob('practice-scenes.json')))

if __name__=='__main__':unittest.main(verbosity=2)
