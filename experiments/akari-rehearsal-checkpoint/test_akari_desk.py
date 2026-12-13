import json
from pathlib import Path
import tempfile
import unittest

from akari_desk import Partner, RestartableGhost
from nerva.conversation import Inbox

class BrainTransport:
    def __init__(self,actions):
        self.actions=iter(actions)
        self.prompts=[]
    def request(self,path,payload,timeout):
        self.prompts.append(payload["prompt"])
        op,num,field,reply=next(self.actions)
        return {"content":json.dumps({"op":op,"file":num,"field":field,"reply":reply},ensure_ascii=False)}

class DeskTest(unittest.TestCase):
    def test_partner_acts_and_receives_outcomes_without_a_director(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            (folder/"工程.txt").write_text("搬入時刻：14時\n",encoding="utf-8")
            (folder/"訂正.txt").write_text("搬入時刻：15時\n",encoding="utf-8")
            with Inbox(folder) as box:
                box.register("舞台",folder,["工程.txt","訂正.txt"])
                box.register("教材",folder,["訂正.txt"])
            ghost=RestartableGhost(folder/"ghost.sqlite3",resume_elapsed=False)
            try:
                brain=BrainTransport([("check",1,"搬入時刻",""),("check",2,"搬入時刻",""),
                                      ("compare",0,"搬入時刻",""),("answer",0,"","答えは19時です")])
                body=Partner(folder,brain,ghost)
                r=body.turn("舞台","二つを見て違いがあるか教えて")
                self.assertEqual(r["state"],"answered")
                self.assertIn("不一致",r["text"])
                self.assertIn("14時",r["text"])
                self.assertIn("15時",r["text"])
                self.assertNotIn("19時",r["text"])
                self.assertIn("14時",brain.prompts[1])
                self.assertNotIn("15時",brain.prompts[1])
                self.assertIn("15時",brain.prompts[2])
                brain=BrainTransport([("ask",0,"","確認したい項目を教えてください。")])
                body.brain=brain
                self.assertEqual(body.turn("教材","何か見て")["state"],"clarify")
                self.assertNotIn("二つを見て",brain.prompts[0])
                self.assertNotIn("工程.txt",brain.prompts[0])
                self.assertNotIn("搬入時刻",str(body.experience()))
                brain=BrainTransport([("check",1,"搬入時刻",""),("answer",0,"","完了しました")])
                body.brain=brain
                r=body.turn("舞台","工程.txtと訂正.txtの搬入時刻を確認して")
                self.assertEqual(r["state"],"partial")
                self.assertIn("未確認の指定資料：訂正.txt",r["text"])
                self.assertNotIn("完了しました",r["text"])
                body.brain=BrainTransport([("answer",0,"","Verified.")])
                self.assertEqual(body.turn("舞台","Check the arrival time.")["state"],"partial")
            finally:
                ghost.memory.close()

if __name__=="__main__":unittest.main()
