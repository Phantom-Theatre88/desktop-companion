import json
from contextlib import closing
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from nerva.conversation import Inbox
from nerva.work_compare import find_field, render
from nerva.workdesk import WorkDesk

class LocalModelResponse:
    def request(self, path, payload, timeout):
        self.prompt=payload["prompt"]
        return {"content":'{"kind":"compare","question":"搬入時刻","sources":[1,2,3]}'}

class TestComparison(unittest.TestCase):
    def cli(self,*args):
        return subprocess.check_output([sys.executable,"-m","nerva.conversation","--data-dir",str(self.data),*args],text=True)

    def step(self):
        with closing(WorkDesk(self.data)) as desk:
            return desk.step()

    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root=Path(tmp.name)
        self.data=root/"data"
        self.sources=root/"sources"
        self.sources.mkdir()
        self.names=("初稿.md","工程.csv","確認.txt")
        for filename,content in zip(self.names,("搬出時刻：21時\n搬入時刻：14時\n","項目,値\n搬入時刻,15時\n","搬入時刻: 未定\n")):
            (self.sources/filename).write_text(content,encoding="utf-8")
        for project in ("劇場","図鑑"):
            self.cli("project",project,str(self.sources),*self.names)

    def test_natural_intake_separate_progress_and_result_after_restart(self):
        uid=self.cli("say","劇場","全資料を照合して、搬入時刻が一致するか教えて").strip()
        with Inbox(self.data) as box:
            model=LocalModelResponse()
            self.assertEqual(box.dispatch(model)["state"],"accepted")
            self.assertIn("搬入時刻が一致するか",model.prompt)
            self.assertNotIn(str(self.sources),model.prompt)
        self.assertEqual(self.step(),(uid,"source_verified"))
        self.assertEqual(json.loads(self.cli("read",uid))["checked"],1)
        self.assertEqual(json.loads(self.cli("history","図鑑")),[])
        self.assertEqual(json.loads(self.cli("history","劇場"))[0]["id"],uid)
        self.assertEqual(self.step(),(uid,"source_verified"))
        self.assertEqual(self.step(),(uid,"source_verified"))
        self.assertEqual(self.step(),(uid,"done"))
        result=self.cli("read",uid)
        self.assertIn("記載は不一致",result)
        self.assertIn("値を特定できない",result)
        self.assertIn("L2: 14時",result)
        self.assertIn("L2: 15時",result)
        self.assertIn("値を確認できず",result)
        self.assertNotIn("21時",result)

    def test_changed_source_rechecked_before_conclusion(self):
        with closing(WorkDesk(self.data)) as desk:
            uid=desk.submit(self.sources,"搬入時刻",list(self.names[:2]),kind="compare")
            desk.step()
            desk.step()
        (self.sources/self.names[0]).write_text("搬入時刻：15時\n",encoding="utf-8")
        self.assertEqual(self.step(),(uid,"source_changed"))
        self.assertEqual(self.step(),(uid,"source_verified"))
        self.assertEqual(self.step(),(uid,"done"))
        with closing(WorkDesk(self.data)) as desk:
            result=desk.status(uid)["result"]
            self.assertIn("全資料の記載が一致",result)
            self.assertNotIn("14時",result)

    def test_missing_invalid_field_or_duplicate_not_reported_as_match(self):
        found=find_field("搬入時刻","搬入時刻：14時\n搬入時刻：15時","a.txt")
        self.assertEqual(found["state"],"ambiguous")
        self.assertIn("一致は判定できません",render("搬入時刻",[("a.txt",found),("b.txt",{"state":"missing","rows":[]})]))
        uid=self.cli("say","劇場","全資料を何かの条件で照合して").strip()
        with Inbox(self.data) as box:
            self.assertEqual(box.dispatch(LocalModelResponse())["state"],"clarify")
            self.assertIn("照合したい項目名",box.read(uid)["reply"])

    def test_structured_csv_line_provenance_and_malformed(self):
        self.assertEqual(find_field("搬入時刻",'備考,"複数\n行"\n搬入時刻,14時\n',"a.csv"),
                         {"state":"known","rows":[(3,"14時")]})
        with self.assertRaises(ValueError):
            find_field("搬入時刻",'搬入時刻,"未完了',"a.csv")

if __name__=="__main__":
    unittest.main()
