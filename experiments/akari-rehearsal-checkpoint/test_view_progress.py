import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from contextlib import closing
import sqlite3
import unittest
from unittest.mock import patch

from run_akari_independent import accept, run
from nerva.view_memory import ViewMemory
from test_akari_independent import BrainDouble
from world_clock import open_world

class ViewProgress(unittest.IsolatedAsyncioTestCase):
    def test_repeated_view_is_not_reading_or_an_indefinite_block(self):
        subject={'id':'a','relative_m':[0.,.1,1.3],'detail':'distant','route_observed':'blocked'}
        scene={'room_heading':0,'place':'one','visible':[subject]}
        command={'intent':'inspect','object':'a'}
        receipt={'constraints_ok':True,'world_status':'observed',
                 'inspection_view':{'relative_m':subject['relative_m']},'inspected_detail':'marks_out_of_range'}
        with TemporaryDirectory() as temp:
            p=Path(temp)/'experience.sqlite'
            with closing(sqlite3.connect(p)) as conn:
                store=ViewMemory(conn)
                self.assertIsNone(store.observe(scene,command,{**receipt,'world_status':'occluded'},1))
                self.assertEqual(store.observe(scene,command,receipt,2)['looks'],1)
                self.assertEqual(store.observe(scene,command,receipt,3)['progress'],'no_new_visual_evidence')
            with closing(sqlite3.connect(p)) as conn:
                store=ViewMemory(conn)
                self.assertEqual(store.current(scene)[0]['previous_unresolved'],'marks_still_out_of_range')
                self.assertEqual(store.current(scene)[0]['looks_from_same_view'],2)
                moved={**scene,'visible':[{**subject,'relative_m':[.3,.1,1.3]}]}
                self.assertEqual(store.current(moved)[0]['status'],'current_view_differs')
                freed={**scene,'visible':[{**subject,'route_observed':'clear'}]}
                self.assertEqual(store.current(freed)[0]['status'],'current_view_differs')
                self.assertEqual(store.current({**scene,'place':'other'}),[])
                self.assertEqual(store.current({**scene,'visible':[]}),[])

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires Godot and avatar")
    async def test_real_body_distinguishes_repeat_and_accepts_nonforced_alternative(self):
        for alternative in ('keep_looking','choose_other_position'):
            with self.subTest(alternative=alternative), TemporaryDirectory() as temp:
                class Trial(BrainDouble):
                    def form_purpose(self, packet):
                        previous=packet.get('view_history',[])
                        if previous and previous[0]['looks_from_same_view']>=2:
                            assert previous[0]['previous_unresolved']=='marks_still_out_of_range'
                            if alternative=='choose_other_position':
                                return {'verb':'reposition','target':'fixture_label',
                                        'purpose':'I want a different view','turn_deg':48,'stride_cm':20}
                        return {'verb':'inspect','target':'fixture_label','purpose':'See the label'}
                folder=Path(temp)
                world=open_world(folder/"environment")
                data=json.loads(world.read_text())
                data["test_fixture_z"]=1.23
                data["room_motion"]={"first_move_s":22.,"static_items":["fixture_label"]}
                world.write_text(json.dumps(data))
                results=[]
                def collect(g,b,c):
                    r=accept(g,b,c)
                    results.append((r,c))
                    return r
                with patch("run_akari_independent.accept",collect):
                    self.assertEqual(await run(folder,os.environ['AKARI_TEST_GODOT'],True,3,Trial,motor_mode='frozen'),3)
                assert [r.get('inspection_progress') for r,c in results[:2]]==['view_or_evidence_changed','no_new_visual_evidence'], results
                last,command=results[-1]
                if alternative=='choose_other_position':
                    self.assertEqual(last['verb'],'reposition')
                    self.assertGreater(last['evidence']['body']['displacement_xz_m'][0],.09)
                else:
                    self.assertEqual(last['verb'],'wait')
                    self.assertEqual(command['reason'],'same_view_yielded_no_new_evidence')
                    self.assertIsNone(last['evidence']['body']['travel_m'])

