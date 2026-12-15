from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nerva.explicit_evidence import named_snapshot


class NamedEvidenceTest(unittest.TestCase):
    def test_explicit_source_only_and_no_partial_claim(self):
        with TemporaryDirectory() as root:
            p=Path(root).resolve()
            (p/"basis.txt").write_text("搬入：15時\n集合場所：舞台袖\n")
            (p/"unrelated.txt").write_text("別件")
            allow=["basis.txt","unrelated.txt"]
            named={"basis.txt"}
            def observe(message,check=True):
                return named_snapshot(p,allow,named,message,drafting=False,requested_check=check)
            evidence=observe("basis.txtの搬入と集合場所を確認して")
            self.assertEqual(len(evidence),1)
            self.assertEqual(evidence[0][0]["rows"],[(1,"搬入：15時"),(2,"集合場所：舞台袖")])
            for message in ["basis.txtは確認しないで","basis.txtとunapproved.txtを確認して"]:
                self.assertEqual(observe(message),[])
            self.assertEqual(observe("basis.txt",False),[])
            (p/"basis.txt").write_text("長"*1200)
            self.assertEqual(observe("basis.txtを確認して"),[])


    def test_normal_question_reads_only_the_named_approved_file(self):
        from akari_desk import Partner, RestartableGhost
        from nerva.conversation import Inbox
        class LocalTransport:
            ollama=True
            def request(self, path, body, timeout):
                return {"content": '{"operation":null,"utterance":{"kind":"reply","text":"19時"}}'}
        with TemporaryDirectory() as root:
            p=Path(root).resolve()
            (p/"notice.txt").write_text("集合時刻：17:30。集合場所：舞台袖。",encoding="utf-8")
            (p/"unrelated.txt").write_text("別件：表示してはいけない",encoding="utf-8")
            with Inbox(p) as box:
                box.register("AKARI",p,["notice.txt","unrelated.txt"])
            ghost=RestartableGhost(p/"ghost.sqlite3",resume_elapsed=False)
            try:
                desk=Partner(p,LocalTransport(),ghost)
                reply=desk.turn("AKARI","notice.txtの集合時刻と場所を教えて。")
                self.assertEqual(reply["state"],"answered")
                self.assertIn("17:30",reply["text"])
                self.assertIn("舞台袖",reply["text"])
                self.assertNotIn("19時",reply["text"])
                self.assertNotIn("別件",reply["text"])
                skipped=desk.turn("AKARI","notice.txtを読まずに集合場所を教えて。")
                self.assertEqual(skipped["state"],"partial")
                self.assertNotIn("舞台袖",skipped["text"])
            finally:
                ghost.memory.close()
