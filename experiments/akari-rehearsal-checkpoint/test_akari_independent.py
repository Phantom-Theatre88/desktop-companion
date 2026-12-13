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

    @unittest.skipUnless(os.environ.get('AKARI_TEST_GODOT') and
         (Path(__file__).parent/'assets'/'pixiv-baseline.vrm').is_file(),'requires local Godot and verified public avatar')
    def test_godot_adapter_two_starts_same_ghost_without_director(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            BrainDouble.calls.clear()
            self.assertEqual(asyncio.run(run(folder,os.environ['AKARI_TEST_GODOT'],True,3,BrainDouble)),3)
            self.assertIsNotNone(BrainDouble.calls[1]['previous_body'])
            self.assertEqual(asyncio.run(run(folder,os.environ['AKARI_TEST_GODOT'],True,2,BrainDouble)),2)
            with sqlite3.connect(folder/'ghost.sqlite3') as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM clock_checkpoint').fetchone()[0],1)
            self.assertEqual(len(BrainDouble.calls),5)
            for call in BrainDouble.calls:
                ids={o['id'] for o in call['visible']}
                self.assertTrue(ids.issubset({'paper','lamp','fixture_label'}),ids)
            self.assertFalse(any(folder.rglob('practice-scenes.json')))

if __name__=='__main__':unittest.main(verbosity=2)
