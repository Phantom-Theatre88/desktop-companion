import asyncio
from contextlib import closing
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from nerva.object_words import ObjectWords,lesson_input
from nerva.conversation import Inbox
from run_akari_independent import accept,run
from test_akari_independent import BrainDouble

OPTICS={'shape':'rectangular','extent_cm':[20,11,8],'color':'898a95'}
def test_scene(room='lab',ident='a',optics=None):
    return {'place':room,'visible':[{'id':ident,'kind':'item','optics':OPTICS if optics is None else optics}]}

class WordsTest(unittest.IsolatedAsyncioTestCase):
    def test_grounded_name_persists_as_claim_not_proof_of_identity_or_use(self):
        intent={'id':'one','object':'a','step':1,'intent':'inspect'}
        actual={**intent,'world_status':'observed','constraints_ok':True,'inspected_optics':OPTICS}
        with TemporaryDirectory() as temp:
            f=Path(temp)/'ghost.sqlite3'
            with closing(sqlite3.connect(f)) as db:
                m=ObjectWords(db)
                m.inspect(test_scene(),intent,{**actual,'world_status':'occluded'},100)
                self.assertIsNone(m.offer(test_scene(),101)[1])
                m.inspect(test_scene(),intent,actual,102)
                description,record=m.offer(test_scene(),103)
                self.assertNotIn('本棚',description)
                self.assertIn("名前はまだ分からない",description)
                self.assertFalse(m.taught('本棚',test_scene(),104))
                m.spoken=record
                self.assertFalse(m.taught('本棚',test_scene(room='different'),105))
                self.assertTrue(m.taught('本棚',test_scene(),106))
            with closing(sqlite3.connect(f)) as db:
                m=ObjectWords(db)
                same=m.candidates(test_scene())
                self.assertEqual(same[0]['match'],'same_observed_object')
                self.assertIn('本棚',m.recall(test_scene()))
                self.assertIn('まだ分からない',m.recall(test_scene(room='next')))
                candidate=m.candidates(test_scene(room='next',ident='other'))
                self.assertEqual(candidate[0]['match'],'similar_observed_features')
                self.assertEqual(candidate[0]['words'],['本棚'])
                self.assertEqual(m.candidates(test_scene(optics={**OPTICS,'color':'00ff00'})),[])
        self.assertEqual(lesson_input('名前は本棚だよ'),('teach','本棚'))
        self.assertIsNone(lesson_input('それは違う'))
        self.assertIsNone(lesson_input('明日は何時？'))

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
        (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(), "requires local Godot and avatar")
    async def test_voice_free_taught_name_via_actual_character_text(self):
        class Choice(BrainDouble):
            def form_purpose(self,p):
                return {'verb':'inspect','target':'item_a','purpose':'Notice its visible details'}
        with TemporaryDirectory() as temp:
            folder=Path(temp)
            (folder / "session.txt").write_text("Synthetic local fixture.")
            with Inbox(folder) as box:
                box.register("部屋",folder,["session.txt"])
            read,write=os.pipe()
            replies=[]
            actions=['何が見えた？','名前は本棚だよ','何が見えた？']
            with os.fdopen(read,'r') as reader, os.fdopen(write,'w',buffering=1) as writer:
                def check(g,b,c):
                    result=accept(g,b,c)
                    if len(replies)<len(actions):
                        print(actions[len(replies)],file=writer,flush=True)
                    replies.append((b.get("character_talk",{}),c.get("character_talk",{})))
                    return result
                with patch("run_akari_independent.accept",check), patch("run_akari_independent.Partner.initiate",return_value=None):
                    self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,4,Choice,
                                                desk_project="部屋",desk_stream=reader),4)
            for receipt,command in replies[1:]:
                self.assertTrue(receipt["visible"])
                self.assertEqual(receipt["id"],command["id"])
            self.assertIn('名前はまだ分からない',replies[1][1]['text'])
            self.assertIn('本棚',replies[2][1]['text'])
            self.assertIn('前にKimが',replies[3][1]['text'])
            with closing(sqlite3.connect(folder/'ghost.sqlite3')) as db:
                self.assertEqual(db.execute("SELECT word FROM taught_object_word").fetchall(),[('本棚',)])

