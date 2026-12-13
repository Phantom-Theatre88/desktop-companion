import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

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
        self.broken=False
    def request(self,path,payload=None):
        self.calls.append((path,payload))
        pid=path.split("/")[1]
        if payload:
            value=payload["children"][0]["paragraph"]["rich_text"][0]["text"]["content"]
            self.pages[pid]+="\n\n"+value
            return {"results":[{"type":"paragraph","paragraph":{"rich_text":[{"plain_text":value}]}}]}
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
