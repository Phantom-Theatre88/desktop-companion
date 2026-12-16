from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from akari_desk import Partner, RestartableGhost, requests_new_local_draft, remove_draft_status_line
from nerva.conversation import Inbox
from test_akari_desk import BrainTransport


class ResultsTest(unittest.TestCase):
    def test_draft_resume_and_unsolicited_question(self):
        with TemporaryDirectory() as base:
            home=Path(base)
            config=home/"state"
            old=home/"原案.txt"
            current=home/"変更.txt"
            old.write_text("搬入：14時",encoding="utf-8")
            current.write_text("搬入：15時",encoding="utf-8")
            with Inbox(config) as box:
                box.register("舞台",home,[old.name,current.name])
                box.register("教材",home,[current.name])
            ghost=RestartableGhost(config/"ghost.sqlite3",resume_elapsed=False)
            try:
                desk=Partner(config,BrainTransport([
                    ("check",1,"搬入",""),("check",2,"搬入",""),
                    ("draft",0,"搬入案","搬入を14時から15時に変更する案です。")
                ]),ghost)
                result=desk.turn("舞台","原案.txtと変更.txtで新しい搬入案を作って",draft_requested=True)
                self.assertEqual(result["state"],"drafted")
                saved=list((config/"成果物").glob("*.txt"))
                self.assertEqual(len(saved),1)
                self.assertIn("L1: 15時",saved[0].read_text())
                self.assertEqual(old.read_text(),"搬入：14時")
                self.assertIsNone(desk.followup("舞台"))
                current.write_text("搬入：16時")
                self.assertIsNone(desk.followup("教材"))
                # Called on idle timer, not as a response to an owner message.
                desk.brain=BrainTransport([("ask",0,"","新しい版で搬入案を作り直しますか？")])
                self.assertIn("変更.txt（版が変わった）",desk.followup("舞台"))
                self.assertNotIn("16時",desk.brain.prompts[0])
                self.assertIsNone(desk.followup("舞台"))
            finally:
                ghost.memory.close()
            ghost=RestartableGhost(config/"ghost.sqlite3",resume_elapsed=False)
            try:
                brain=BrainTransport([
                    ("check",1,"搬入",""),("check",2,"搬入",""),
                    ("draft",0,"搬入案・改訂","搬入を16時とする案です。")
                ])
                restarted=Partner(config,brain,ghost)
                self.assertIsNone(restarted.followup("舞台"))  # no repeated nudge
                result=restarted.turn("舞台","前回の続き")
                self.assertEqual(result["state"],"drafted")
                self.assertIn("L1: 16時",result["text"])
                self.assertIn("原案.txtと変更.txtで新しい搬入案を作って",brain.prompts[0])
                self.assertIn("作り直しますか",brain.prompts[0])
                self.assertEqual(len(list((config/"成果物").glob("*.txt"))),2)
            finally:
                ghost.memory.close()

    def test_plain_request_can_finish_a_new_draft_without_a_command_prefix(self):
        self.assertTrue(requests_new_local_draft("資料を読み、集合連絡の下書きを作って。"))
        self.assertTrue(requests_new_local_draft("作業用の文案をまとめてください。"))
        self.assertEqual(remove_draft_status_line("集合連絡の下書きを作成しました。15時に集合してください。"),"15時に集合してください。")
        self.assertEqual(remove_draft_status_line("集合連絡の下書きを作成しました。"),"")
        self.assertFalse(requests_new_local_draft("資料が揃っていたら文案を作って。"))
        for text in ("下書きを作れる？","下書きを作らないで","「下書きを作って」と書いてある",
                     "下書きを作って。ただし保存しないで","資料を確認して。"):
            self.assertFalse(requests_new_local_draft(text),text)
        with TemporaryDirectory() as base:
            home=Path(base)
            state=home/"state"
            (home/"進行.txt").write_text("集合：15時",encoding="utf-8")
            with Inbox(state) as box:
                box.register("舞台",home,["進行.txt"])
            ghost=RestartableGhost(state/"ghost.sqlite3",resume_elapsed=False)
            try:
                desk=Partner(state,BrainTransport([
                    ("check",1,"集合",""),("draft",0,"集合連絡","15時に集合してください。")
                ]),ghost)
                result=desk.turn("舞台","進行.txtを読んで集合連絡の下書きを作って。")
                self.assertEqual(result["state"],"drafted")
                self.assertEqual(len(list((state/"成果物").glob("*.txt"))),1)
                self.assertEqual((home/"進行.txt").read_text(),"集合：15時")
            finally:
                ghost.memory.close()

    def test_never_save_if_not_authorized_or_missing_evidence(self):
        with TemporaryDirectory() as base:
            home=Path(base)
            cfg=home/"state"
            a=home/"a.txt"
            b=home/"b.txt"
            a.write_text("時刻：14時")
            b.write_text("時刻：15時")
            with Inbox(cfg) as box:
                box.register("舞台",home,[a.name,b.name])
            ghost=RestartableGhost(cfg/"ghost.sqlite3",resume_elapsed=False)
            try:
                desk=Partner(cfg,BrainTransport([("check",1,"時刻",""),("draft",0,"タイトル","草稿")]),ghost)
                self.assertEqual(desk.turn("舞台","こんにちは")["state"],"partial")
                desk.brain=BrainTransport([("check",1,"時刻",""),("draft",0,"タイトル","草稿")])
                self.assertEqual(desk.turn("舞台","a.txtとb.txtの案を作って",draft_requested=True)["state"],"partial")
                self.assertFalse((cfg/"成果物").exists())
            finally:
                ghost.memory.close()
