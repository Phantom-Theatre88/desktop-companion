import json
from pathlib import Path
import tempfile
import subprocess
import sys
import unittest

from nerva.conversation import Inbox
from nerva.workdesk import WorkDesk

class ScriptedTransport:
    """Replace the model response, never the real local mailbox, router or file worker."""
    def __init__(self, *responses):
        self.responses = iter(responses)
        self.prompts = []
    def request(self, path, payload, timeout):
        self.prompts.append(payload["prompt"])
        response = next(self.responses)
        if isinstance(response, Exception):
            raise response
        return {"content": json.dumps(response, ensure_ascii=False)}

def review(question, *sources):
    return {"kind":"review","question":question,"sources":list(sources)}

class TestConversation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.data = root/"data"
        for name, text in (("劇場","搬入 14時"),("図鑑","搬入 19時")):
            path = root/name
            path.mkdir()
            (path/"工程.txt").write_text(text, encoding="utf-8")
            self.cli("project", name, str(path), "工程.txt")

    def cli(self, *args):
        return subprocess.check_output([sys.executable,"-m","nerva.conversation",
            "--data-dir",str(self.data),*args], text=True).strip()

    def test_two_projects_kept_separate_after_restart(self):
        a = self.cli("say","劇場","工程.txtを読んで搬入時刻を教えて")
        b = self.cli("say","図鑑","工程.txtの搬入時刻が知りたい")
        engine = ScriptedTransport(review("搬入時刻",1), review("搬入時刻",1))
        with Inbox(self.data) as box:
            self.assertEqual(box.dispatch(engine)["state"],"accepted")
        desk = WorkDesk(self.data)
        self.assertEqual(desk.step(),(a,"source_verified"))
        desk.close()
        with Inbox(self.data) as box:
            self.assertEqual(box.dispatch(engine)["state"],"accepted")
        desk = WorkDesk(self.data)
        self.assertEqual(desk.step(),(a,"done"))
        self.assertEqual(desk.step(),(b,"source_verified"))
        self.assertEqual(desk.step(),(b,"done"))
        desk.close()
        self.assertIn("L1: 搬入 14時",self.cli("read",a))
        self.assertNotIn("19時",self.cli("read",a))
        self.assertIn("L1: 搬入 19時",self.cli("read",b))
        self.assertNotIn(self.tmp.name, engine.prompts[0])

    def test_missing_source_and_owned_followup(self):
        with Inbox(self.data) as box:
            a=box.say("劇場","搬入のことを調べて")
            self.assertEqual(box.dispatch(ScriptedTransport(review("搬入",1)))["state"],"clarify")
            with self.assertRaises(ValueError):
                box.say("図鑑","工程.txt",a)
            b=box.say("劇場","工程.txtです。",a)
        with Inbox(self.data) as box:
            engine=ScriptedTransport(review("搬入",1))
            self.assertEqual(box.dispatch(engine)["id"],b)
            self.assertIn("搬入のことを調べて",engine.prompts[0])
            self.assertEqual(box.read(b)["work_state"],"queued")

    def test_reject_outside_and_recover_model_outage(self):
        with Inbox(self.data) as box:
            a=box.say("劇場","/outside.txtを読んで")
            self.assertEqual(box.dispatch(ScriptedTransport(OSError("offline")))["state"],"pending")
            self.assertEqual(box.dispatch(ScriptedTransport(review("test",9)))["state"],"clarify")
            self.assertEqual(box.read(a)["state"],"clarify")
        desk=WorkDesk(self.data)
        self.assertIsNone(desk.step())
        desk.close()

    def test_committed_work_is_not_duplicated_on_restart(self):
        with Inbox(self.data) as box:
            a=box.say("劇場","工程.txtを確認して")
            row=box.db.execute("SELECT root FROM inbox WHERE id=?",(a,)).fetchone()
            desk=WorkDesk(self.data)
            desk.submit(row["root"],"搬入",["工程.txt"],job_id=a)
            desk.close()
        with Inbox(self.data) as box:
            self.assertEqual(box.dispatch(ScriptedTransport())["state"],"accepted")
            self.assertIsNone(box.dispatch(ScriptedTransport()))

if __name__ == "__main__":
    unittest.main()
