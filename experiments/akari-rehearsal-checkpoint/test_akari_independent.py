"""No model weights or KURA process: local boundary verification."""
import asyncio
from contextlib import closing
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
import unittest

from run_akari_independent import IndependentGhost, accept, decide, observation, run
from ghost_clock import wall_ms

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

    def test_observed_experience_outlives_other_actions_and_informs_novel_subject(self):
        class RecallBrain(BrainDouble):
            def form_purpose(self,p):
                if p['recalled_observations']:
                    return {'verb':'inspect','target':'unseen-card','purpose':'Learn its markings without assuming its route'}
                return {'verb':'approach','target':'unseen-card','purpose':'Read a new card'}
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ghost.sqlite3'
            g=IndependentGhost(path)
            at=wall_ms()
            prior={'place':'east-room','visible':[{'id':'old-card','visible_form':'signal_panel'}]}
            cmd={'id':'older-approach','intent':'approach','object':'old-card','purpose':'Read earlier label'}
            measured={'constraints_ok':True,'world_status':'path_interrupted',
                      'locomotion':{'distance_advanced_m':.114}}
            g.experience.remember(prior,cmd,measured,at)
            g.experience.remember(prior,{**cmd,'id':'outage'},{**measured,'world_status':'body_unavailable'},at)
            g.runtime.curiosity=.9
            # Another, unrelated action is now the 'last result'.
            idle=asyncio.run(decide(g,BrainDouble(),observation({'visible':[]},0),None,'idle'))
            accept(g,{'id':'idle','step':0,'object':'','world_status':'idle','constraints_ok':True},idle)
            g.memory.close()
            g=IndependentGhost(path)
            try:
                seen=observation({'visible':[{'id':'unseen-card','visibility':'visible','kind':'item',
                    'visible_form':'signal_panel','distance':1.1,'brightness':.8,'route_observed':'clear'}]},0)
                recalled=g.experience.relevant(seen)
                self.assertEqual(len(recalled),1)
                self.assertEqual(recalled[0]['match'],'similar_observed_form')
                self.assertEqual(recalled[0]['measured_travel_m'],.114)
                d=asyncio.run(decide(g,RecallBrain(),seen,g.last_body,'new-point'))
                self.assertEqual((d['intent'],d['choice_source']),('inspect','brain_ghost'))
                self.assertEqual(g.experience.relevant({**seen,'visible':[]}),[])
            finally:g.memory.close()

    def test_motor_carries_only_supported_improvement_into_an_unseen_room(self):
        from nerva.motor_practice import MotorPractice
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ghost.sqlite3'
            def obs(room,distance):
                return observation({'place':room,'visible':[{'id':'fixture_label','visibility':'visible',
                    'route_observed':'clear','detail':'distant','distance':distance}]},0)
            command={'intent':'approach','object':'fixture_label'}
            def actual(uid,plan,quality):
                speed,stride,period=plan['settings']['gait']
                return {'id':uid,'world_status':'approached','constraints_ok':True,'head_yaw':.01,
                    'requested_yaw':.01,'practice_readback':{'recipe':plan['recipe'],'samples':25,
                    'upper':quality,'legs':quality},'locomotion':{'travel_time_s':2.,'settled':True,
                    'footfalls':4,'support_error_m':.001,'body_xyz':[0.,.6,.5],'desired_z':.5,
                    'speed_m_s':speed,'stride_m':stride,'step_period_s':period}}
            with closing(sqlite3.connect(path)) as db:
                m=MotorPractice(db,'train',version=7)
                for j,(room,distance) in enumerate((('workroom',1.02),('storage',1.28))):
                    for k in range(2):
                        uid=f'{j}-{k}'
                        plan=m.propose(obs(room,distance),command)
                        self.assertEqual(plan['recipe'],k)
                        proof=actual(uid,plan,1.-.12*k)
                        self.assertEqual(m.accept(plan,{**proof,'world_status':'path_interrupted'},uid)['state'],
                                         'excluded-environment')
                        bad={**proof,'locomotion':{**proof['locomotion'],'stride_m':.99}}
                        self.assertEqual(m.accept(plan,bad,uid)['state'],'no-readback')
                        m.accept(plan,proof,uid)
                    if j==0:self.assertEqual(m.champion(m.history()),0)
            with closing(sqlite3.connect(path)) as db:
                m=MotorPractice(db,'frozen',version=7)
                self.assertEqual(len(m.history()),4)
                new=m.propose(obs('passage',1.15),command)
                self.assertEqual(new['recipe'],1)
                self.assertNotIn(new['scene'],{row[0] for row in m.history()})
                self.assertEqual(m.accept(new,actual('unseen',new,.88),'unseen')['state'],'frozen')
                self.assertEqual(len(m.history()),4)
                self.assertIsNone(m.propose(obs('passage',1.15),{'intent':'wait','object':''}))

    def test_power_off_is_neither_awake_waiting_nor_sleep_reset(self):
        with tempfile.TemporaryDirectory() as tmp:
            path=Path(tmp)/'ghost.sqlite3'
            at=wall_ms()
            g=IndependentGhost(path, at_ms=at)
            g.runtime.boredom=.49
            g.runtime.sleepiness=.27
            g.checkpoint(at_ms=at)
            g.memory.close()
            g=IndependentGhost(path,at_ms=at+12*3600_000)
            try:
                self.assertEqual(g.resume_gap,12*3600_000)
                self.assertAlmostEqual(g.runtime.boredom,.49)
                self.assertAlmostEqual(g.runtime.sleepiness,.27)
            finally:g.memory.close()

    @unittest.skipUnless(os.environ.get('AKARI_TEST_GODOT') and
         (Path(__file__).parent/'assets'/'pixiv-baseline.vrm').is_file(),'requires local Godot and verified public avatar')
    def test_godot_adapter_two_starts_same_ghost_without_director(self):
        from nerva.conversation import Inbox
        class LiveTestBrain(BrainDouble):
            def request(self, path, payload, timeout):
                self.assert_valid_prompt(payload["prompt"])
                return {"content": '{"kind":"review","question":"搬入","sources":[1]}'}
            def assert_valid_prompt(self, text):
                if "工程.txtの搬入時刻" not in text:
                    raise AssertionError("owner request not delivered to Brain")
            def form_purpose(self,p):
                thing=next((o for o in p['visible'] if o.get('route_observed')=='clear'),None)
                if not thing:return None
                return {'verb':'approach','target':thing['id'],'purpose':'Read a visible object at a useful distance'}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            BrainDouble.calls.clear()
            (folder/"工程.txt").write_text("搬入は14時", encoding="utf-8")
            with Inbox(folder) as box:
                box.register("劇場", folder, ["工程.txt"])
                work_id = box.say("劇場", "工程.txtの搬入時刻を教えて")
            self.assertEqual(asyncio.run(run(folder,os.environ['AKARI_TEST_GODOT'],True,3,LiveTestBrain)),3)
            self.assertEqual(BrainDouble.calls[1]['previous_body']['world_status'],'approached')
            evidence=BrainDouble.calls[1]['previous_body']['evidence']
            self.assertEqual(evidence['motion_observations'],1)
            self.assertIsNone(evidence['motion_revision'])
            self.assertEqual(BrainDouble.calls[1]['previous_body']['choice_source'],'brain_ghost')
            self.assertEqual(BrainDouble.calls[1]['previous_body']['motor_learning']['state'],'recorded')
            with closing(sqlite3.connect(folder/'ghost.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM nerve_practice WHERE version=7').fetchone()[0],1)
            self.assertEqual(asyncio.run(run(folder,os.environ['AKARI_TEST_GODOT'],True,2,LiveTestBrain)),2)
            with closing(sqlite3.connect(folder/'ghost.sqlite3')) as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM clock_checkpoint').fetchone()[0],1)
            self.assertEqual(len(BrainDouble.calls),5)
            self.assertIsNotNone(BrainDouble.calls[3]['previous_body'])
            for call in BrainDouble.calls:
                ids={o['id'] for o in call['visible']}
                self.assertTrue(ids.issubset({'paper','lamp','fixture_label','item_a','item_b','room-moving-shape'}),ids)
            self.assertFalse(any(folder.rglob('practice-scenes.json')))
            with Inbox(folder) as box:
                self.assertIn('搬入は14時', box.read(work_id)['result'])

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires local Godot and avatar")
    def test_normal_mode_inspection_returns_mesh_evidence_and_restores_memory(self):
        class InspectBrain(BrainDouble):
            def form_purpose(self, packet):
                candidate=next(o for o in packet["visible"] if o["id"]=="item_a")
                assert candidate["meaning_unknown"] is True
                assert candidate["optics"]=={"shape":"rectangular","extent_cm":[20,11,8],"color":"898a95"}
                assert not candidate.get("visible_form")
                return {"verb":"inspect","target":candidate["id"],"purpose":"Observe an unfamiliar surface"}
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp)
            BrainDouble.calls.clear()
            g=IndependentGhost(folder/"ghost.sqlite3")
            g.runtime.curiosity=.88
            g.runtime.sleepiness=.0
            g.checkpoint()
            g.memory.close()
            engine=os.environ["AKARI_TEST_GODOT"]
            for expected in ["unexamined","familiar_feature"]:
                self.assertEqual(asyncio.run(run(folder,engine,True,1,InspectBrain)),1)
                notice=next(n for n in BrainDouble.calls[-1]["object_recognition"] if n["target"]=="item_a")
                self.assertEqual(notice["recognition"],expected)
                self.assertFalse((folder/"rehearsal-environment").exists())
            with closing(sqlite3.connect(folder/"ghost.sqlite3")) as db:
                self.assertIn(("rectangular:20x11x8","color:898a95"),
                    db.execute("SELECT shape,feature FROM observed_object_features").fetchall())

if __name__=='__main__':unittest.main(verbosity=2)
