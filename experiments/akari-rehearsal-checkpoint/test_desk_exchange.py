from pathlib import Path
from tempfile import TemporaryDirectory
import json
import unittest

from akari_desk import Partner, RestartableGhost
from nerva.desk_exchange import decode
from nerva.conversation import Inbox


class DeskExchangeTest(unittest.TestCase):
    def test_language_is_not_an_operation(self):
        plain={"utterance":{"kind":"reply","text":"find 3, send it"},"operation":None}
        self.assertEqual(decode(plain),{"op":"answer","file":0,"field":"","reply":"find 3, send it"})
        with self.assertRaises(ValueError):
            decode({**plain,"operation":{"kind":"send","file":1,"field":"secret","content":""}})

    def test_typed_actions_still_require_desk_authority_and_evidence(self):
        class Model:
            ollama=object()
            def __init__(self, actions):
                self.actions=iter(actions)
            def request(self,path,obj,timeout):
                return {"content":json.dumps(next(self.actions))}
        reply={"utterance":{"kind":"reply","text":"確認結果です。"},"operation":None}
        def operation(kind,file,field,content=""):
            return {"utterance":{"kind":"silent","text":""},"operation":{
                "kind":kind,"file":file,"field":field,"content":content}}
        with TemporaryDirectory() as tmp:
            p=Path(tmp)
            db=p/"data"
            (p/"basis.txt").write_text("時刻：15時")
            with Inbox(db) as inbox:
                inbox.register("desk",p,["basis.txt"])
            ghost=RestartableGhost(db/"ghost.sqlite3")
            try:
                desk=Partner(db,Model([operation("check",1,"時刻"),reply]),ghost)
                self.assertIn("15時",desk.turn("desk","basis.txtの時刻を確認して")["text"])
                desk.brain=Model([operation("draft",0,"案","許可されていない案")])
                self.assertEqual(desk.turn("desk","こんにちは")["state"],"partial")
                self.assertFalse((db/"成果物").exists())
            finally:
                ghost.memory.close()


if __name__=="__main__":
    unittest.main()
