import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from uuid import uuid4

from akari_desk import Partner, RestartableGhost
from nerva.conversation import Inbox
from nerva.notion_memory import MemoryUnavailable, NotionMemory, latest_notes
from test_akari_desk import BrainTransport

LOCK="11111111-1111-4111-8111-111111111111"
NOTES="22222222-2222-4222-8222-222222222222"
OTHER="33333333-3333-4333-8333-333333333333"


class NotionDouble(NotionMemory):
    def __init__(self):
        self.pages={LOCK:"## 制作LOCK\n検証済みの値だけ使う。\n## 対象外\n隣の節を渡さない。",NOTES:"現在は搬入口の照合から再開。"}
        self.calls=[]
        self.blocks={}
        self.broken=False
    def request(self,path,payload=None):
        self.calls.append((path,payload))
        pid=path.split("/")[1]
        if payload:
            value=payload["children"][0]["paragraph"]["rich_text"][0]["text"]["content"]
            self.pages[pid]+="\n\n"+value
            uid=str(uuid4())
            row={"id":uid,"type":"paragraph","parent":{"type":"page_id","page_id":pid},
                 "paragraph":{"rich_text":[{"plain_text":value}]}}
            self.blocks[uid]=row
            return {"results":[row]}
        if path.startswith("blocks/"):
            return self.blocks[pid]
        return {"object":"page_markdown","id":pid,"markdown":self.pages[pid],
                "truncated":self.broken,"unknown_block_ids":[]}


class TestNotionDesk(unittest.TestCase):
    def test_latest_work_memory_and_owner_only_write(self):
        with TemporaryDirectory() as d:
            folder=Path(d)
            f=folder/"資料.txt"
            f.write_text("搬入：14時",encoding="utf-8")
            with Inbox(folder) as box:
                box.register("舞台",folder,[f.name])
                box.register("教材",folder,[f.name])
                box.bind_notion("舞台", LOCK,"制作LOCK",NOTES)
                with self.assertRaises(ValueError):
                    box.bind_notion("教材",LOCK,"制作LOCK",LOCK)
            notion=NotionDouble()
            ghost=RestartableGhost(folder/"ghost.sqlite3",resume_elapsed=False)
            try:
                brain=BrainTransport([("answer",0,"","前回の続きですね。"),
                                      ("answer",0,"","了解しました。"),
                                      ("answer",0,"","教材の続きです。")])
                desk=Partner(folder,brain,ghost,notion)
                res=desk.turn("舞台","どこまでやった？")
                self.assertEqual(res["state"],"answered")
                self.assertIn(NOTES.replace("-",""),res["text"])
                self.assertIn("搬入口の照合から再開",brain.prompts[0])
                self.assertNotIn("隣の節",brain.prompts[0])
                self.assertTrue(all(payload is None for _,payload in notion.calls))
                desk.remember("舞台","次は客席の配線を確認。")
                with self.assertRaises(ValueError):
                    desk.remember("教材","書き込み禁止")
                desk.turn("舞台","今日は何から？")
                self.assertIn("次は客席の配線を確認",brain.prompts[1])
                desk.turn("教材","今日は何から？")
                self.assertNotIn("客席の配線",brain.prompts[2])
                self.assertNotIn("客席の配線",str(desk.experience()))
                self.assertEqual([path for path,payload in notion.calls if payload],
                                 [f"blocks/{NOTES}/children"])
                notion.broken=True
                self.assertEqual(desk.turn("舞台","続けて")["state"],"blocked")
                self.assertEqual(len(brain.prompts),3)
            finally:
                ghost.memory.close()

    def test_changed_notion_cannot_finalize(self):
        with TemporaryDirectory() as d:
            folder=Path(d)
            f=folder/"資料.txt"
            f.write_text("使用可",encoding="utf-8")
            with Inbox(folder) as box:
                box.register("舞台",folder,[f.name])
                box.bind_notion("舞台",LOCK,"制作LOCK",NOTES)
            notion=NotionDouble()
            class Brain:
                def request(self,*args,**kwargs):
                    notion.pages[NOTES]="変更した記録"
                    return {"content":json.dumps({"op":"answer","file":0,"field":"","reply":"完了です"})}
            ghost=RestartableGhost(folder/"ghost.sqlite3",resume_elapsed=False)
            try:
                r=Partner(folder,Brain(),ghost,notion).turn("舞台","前回の続きは？")
                self.assertEqual(r["state"],"source_changed")
                self.assertNotIn("完了です",r["text"])
            finally:
                ghost.memory.close()

    def test_memory_keeps_complete_recent_entries(self):
        entries = ["古い " + "旧" * 310, "前回 " + "前" * 310, "最新 " + "新" * 310]
        self.assertEqual(latest_notes("\n\n".join(entries)), "\n\n".join(entries[1:]))
        with self.assertRaises(MemoryUnavailable):
            latest_notes("以前の記録。\n\n" + "新" * 741)

    def test_new_session_resumes_explicit_notion_draft_with_current_evidence(self):
        from nerva.notion_memory import draft_handoff
        class LocalBrain:
            ollama=True
            def request(self, path, payload, timeout):
                assert '集合時刻：17:30' in payload["prompt"]
                assert '連絡文を作る' in payload["prompt"]
                return {"content":json.dumps({"operation":{"kind":"draft","file":0,
                        "field":"集合連絡","content":"17:30に舞台袖に集合してください。"},
                        "utterance":{"kind":"silent","text":""}},ensure_ascii=False)}
        with TemporaryDirectory() as temp:
            root=Path(temp)
            (root/"notice.txt").write_text("集合時刻：17:30。集合場所：舞台袖。",encoding="utf-8")
            notion=NotionDouble()
            ghost=RestartableGhost(root/"ghost.sqlite3",resume_elapsed=False)
            try:
                with Inbox(root) as box:
                    box.register("舞台",root,["notice.txt"])
                    box.bind_notion("舞台",LOCK,"制作LOCK",NOTES)
                # A remote checkpoint, but no local prior conversation or draft.
                notion.remember((LOCK,"制作LOCK",NOTES),draft_handoff("notice.txtを根拠に集合連絡文を作る。"))
                result=Partner(root,LocalBrain(),ghost,notion).turn("舞台","前回の続き")
                self.assertEqual(result["state"],"drafted")
                self.assertIn("17:30",result["text"])
                self.assertIn("舞台袖",result["text"])
                self.assertIn("成果物：",result["text"])
                self.assertIn("L1:",result["text"])
                self.assertEqual((root/"notice.txt").read_text(), "集合時刻：17:30。集合場所：舞台袖。")
                notion.remember((LOCK,"制作LOCK",NOTES),draft_handoff("未登録.txtを根拠に連絡文を作る。"))
                self.assertEqual(Partner(root,LocalBrain(),ghost,notion)
                                 .turn("舞台","前回の続き")["state"],"clarify")
            finally:
                ghost.memory.close()

    def test_draft_rejects_asking_permission_again(self):
        from akari_desk import draft_has_body
        self.assertFalse(draft_has_body("notice.txtの本文からスタッフの集合連絡文を作ろうか？"))
        self.assertTrue(draft_has_body("17:30に舞台袖に集合してください。"))

    def test_scoped_resume_creates_artifact_and_verified_handoff_without_source_data(self):
        self.exercise_scoped_handoff(fail_readback=False)

    def test_uncertain_handoff_is_not_sent_twice_after_restart(self):
        self.exercise_scoped_handoff(fail_readback=True)

    def exercise_scoped_handoff(self, *, fail_readback):
        from nerva.notion_memory import draft_handoff
        from unittest.mock import patch
        class LocalBrain:
            ollama=True
            def request(self, path, payload, timeout):
                return {"content":json.dumps({"operation":{"kind":"draft","file":0,
                    "field":"集合連絡","content":"17:30に舞台袖に集合してください。"},
                    "utterance":{"kind":"silent","text":""}},ensure_ascii=False)}
        with TemporaryDirectory() as temp:
            root=Path(temp)
            source="集合時刻：17:30。集合場所：舞台袖。"
            (root/"notice.txt").write_text(source,encoding="utf-8")
            transport=NotionDouble()
            binding=(LOCK,"制作LOCK",NOTES)
            transport.remember(binding,draft_handoff("notice.txtを根拠に集合連絡文を作る。"))
            class LostConfirmation(NotionDouble):
                def request(self,path,payload=None):
                    if path.startswith("blocks/") and payload is None:
                        raise MemoryUnavailable("readback lost")
                    return super().request(path,payload)
            original_lock=transport.pages[LOCK]
            with Inbox(root) as box:
                box.register("舞台",root,["notice.txt"])
                box.bind_notion("舞台",*binding)
            if fail_readback:
                unreliable=LostConfirmation()
                unreliable.pages=transport.pages
                transport=unreliable
            def turn():
                ghost=RestartableGhost(root/"ghost.sqlite3",resume_elapsed=False)
                try:
                    return Partner(root,LocalBrain(),ghost,transport).turn("舞台","前回の続き")
                finally:
                    ghost.memory.close()
            with patch.dict("os.environ",{"AKARI_NOTION_HANDOFF_PAGE":NOTES}):
                result=turn()
                self.assertEqual(result["state"],"handoff_unconfirmed" if fail_readback else "drafted")
                path=Path(result["text"].split("成果物：",1)[1].splitlines()[0])
                self.assertIn("17:30",path.read_text(encoding="utf-8"))
                self.assertEqual((root/"notice.txt").read_text(),source)
                self.assertEqual(transport.pages[LOCK],original_lock)
                self.assertIn("次：Kimの確認待ち",transport.pages[NOTES])
                self.assertNotIn("17:30",transport.pages[NOTES])
                self.assertNotIn(str(root),transport.pages[NOTES])
                if fail_readback:
                    # A stale read cannot safely tell whether the earlier append was stored.
                    transport.pages[NOTES]=transport.pages[NOTES].rsplit("\n\n",1)[0]
                turn()
            writes=[path for path, payload in transport.calls if payload]
            self.assertEqual(writes[-1:], [f"blocks/{NOTES}/children"])
            self.assertEqual(len(writes),1 if fail_readback else 2)

    def test_ordinary_local_draft_is_completed_when_model_only_acknowledges_tool_step(self):
        class LocalBrain:
            ollama=True
            def request(self, path, payload, timeout):
                assert "17:30" in payload["prompt"]
                words=("17:30に舞台袖に集合してください。" if '"draft_candidate"' in payload["prompt"] else "確認します。")
                return {"content":json.dumps({"operation":None,
                        "utterance":{"kind":"reply","text":words}},ensure_ascii=False)}
        with TemporaryDirectory() as temp:
            root=Path(temp)
            content="集合時刻：17:30。集合場所：舞台袖。"
            (root/"notice.txt").write_text(content,encoding="utf-8")
            with Inbox(root) as box:
                box.register("舞台",root,["notice.txt"])
            ghost=RestartableGhost(root/"ghost.sqlite3",resume_elapsed=False)
            try:
                partner=Partner(root,LocalBrain(),ghost)
                pending="notice.txtを根拠に集合の連絡文を作る。"
                result=partner.turn("舞台",pending,draft_requested=True)
                self.assertEqual(result["state"],"drafted")
                self.assertIn("17:30に舞台袖に集合してください。",result["text"])
                target=Path(result["text"].split("成果物：",1)[1].splitlines()[0])
                self.assertIn(content,target.read_text(encoding="utf-8"))
                self.assertEqual((root/"notice.txt").read_text(encoding="utf-8"),content)
            finally:
                ghost.memory.close()
