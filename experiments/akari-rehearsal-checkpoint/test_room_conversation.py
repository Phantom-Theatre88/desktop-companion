import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from akari_desk import Partner
from run_akari_independent import IndependentGhost


class RoomConversation(unittest.TestCase):
    def test_no_scope_only_talk_and_real_contact(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                desk=Partner(folder,None,ghost)
                seen=[]
                def model(packet):
                    seen.append(packet)
                    if len(seen)==1:return {"op":"draft","file":4,"field":"x","reply":"do not execute"}
                    return {"op":"answer","file":0,"field":"","reply":"おかえり。"}
                desk.call=model
                self.assertIsNone(desk._partner_seen_at)
                self.assertIsNone(desk.room_conversation("ただいま"))
                self.assertIsNotNone(desk._partner_seen_at)
                result=desk.room_conversation("何してた？")
                self.assertEqual(result,{"text":"おかえり。"})
                self.assertTrue(all(x["approved_files"]==[] and "heart" in x for x in seen))
                self.assertFalse((folder/"brain-partner.sqlite3").exists())
