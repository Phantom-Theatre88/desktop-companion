"""Integration without model weights or a scripted response in production."""
import asyncio
from contextlib import redirect_stdout, closing
import io
from hashlib import sha256
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from akari_desk import Partner
from nerva.conversation import Inbox
from nerva import talk
from run_akari_independent import IndependentGhost, allows_desk_talk, daily_body_result, run
from test_akari_independent import BrainDouble


class DailyDeskBody(unittest.TestCase):
    def test_text_can_share_observation_or_approach_but_not_a_safety_step(self):
        for intent in ("inspect", "approach", "wait", "acknowledge"):
            self.assertTrue(allows_desk_talk({"intent":intent}, {}))
            self.assertFalse(allows_desk_talk({"intent":intent}, {"brain_context":{"priority":"human_safety"}}))
        for intent in ("sleep", "drowsy", "protective_hold", "cart_watch", "cart_avoid", "yield", "unknown"):
            self.assertFalse(allows_desk_talk({"intent":intent}, {}))
        self.assertTrue(allows_desk_talk({"intent":"sleep"}, {}, unsolicited=False))
        self.assertFalse(allows_desk_talk({"intent":"cart_watch"}, {}, unsolicited=False))

    def test_reject_unmatched_and_save_only_observed_results(self):
        with TemporaryDirectory() as tmp:
            ghost=IndependentGhost(Path(tmp)/"ghost.sqlite3")
            with closing(ghost.memory):
                command={"id":"own-intent","step":1,"social_expression":{"openness":.68}}
                ack={"id":"wrong","step":1,"constraints_ok":True,"social_peak_rad":.047}
                self.assertFalse(daily_body_result(ghost,command,ack))
                self.assertIsNone(ghost.memory.trend(None,"own_social_expression","daily_desk",ghost._wall))
                self.assertTrue(daily_body_result(ghost,command,{**ack,"id":command["id"]}))
                history=ghost.memory.trend(None,"own_social_expression","daily_desk",10**14)
                self.assertEqual(history["count"],1)

    def test_first_meeting_is_generated_and_only_consumed_after_display(self):
        class LocalBrain(BrainDouble):
            def request(self,path,payload,timeout):
                prompt=payload["prompt"]
                assert "落ち着いたお調子者" in prompt and "Kim（キム）" in prompt
                assert '"reason": "kim_invited_first_meeting"' in prompt
                return {"content":json.dumps({"op":"answer","file":0,"field":"",
                                              "reply":"やあ、Kim。ここ、なんか落ち着くね。"})}
        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                desk=Partner(folder,LocalBrain(),ghost)
                ghost.runtime.sleepiness=.0
                ghost.runtime.comfort=.65
                world={"place":"akari-room"}
                self.assertIsNone(desk.first_meeting(lambda:True,world=world))
                self.assertEqual(desk.first_meeting(world=world)[0],"やあ、Kim。ここ、なんか落ち着くね。")
                self.assertEqual(ghost.memory.db.execute("SELECT COUNT(*) FROM desk_first_meeting").fetchone()[0],0)
                desk.finish_first_meeting()
            again=IndependentGhost(folder/"ghost.sqlite3")
            with closing(again.memory):
                self.assertIsNone(Partner(folder,LocalBrain(),again).first_meeting(world=world))

    def test_talk_receipt_checks_viewport_result_not_send(self):
        original="[b]根拠の文言[/b]\n15時"
        packed=talk.pack({"text":original,"id":"test-talk","expression":{"openness":.21,"attention":.5}})
        self.assertEqual(packed["text"],original)
        cmd={"id":"turn","step":3,"character_talk":packed}
        good={"id":"turn","step":3,"constraints_ok":True,"character_talk":{
            "id":"test-talk","visible":True,"text_sha256":sha256(original.encode()).hexdigest()}}
        self.assertTrue(talk.shown(cmd,good))
        self.assertFalse(talk.shown(cmd,{**good,"step":4}))
        for alter in ({"visible":False},{"id":"stale"},{"text_sha256":"wrong"}):
            self.assertFalse(talk.shown(cmd,{**good,"character_talk":{**good["character_talk"],**alter}}))

    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT") and
       (Path(__file__).parent/"assets"/"pixiv-baseline.vrm").is_file(),"requires Godot and avatar")
    def test_one_ghost_from_desk_to_measured_godot_body(self):
        class TextBrain(BrainDouble):
            def request(self,path,payload,timeout):
                reply="ねえ、少し話したいな。" if '"ghost_initiative":' in payload["prompt"] else "おかえり。"
                return {"content":json.dumps({"op":"answer","file":0,"field":"","reply":reply})}
        class ElapsedDesk(Partner):
            def initiate(self,input_waiting=lambda:False,*,defer=False):
                # Fixture only: exercise the real Ghost decision without waiting
                # for a human to pause at the live terminal.
                assert self.ghost.last_scene is not None
                self._partner_seen_at=self.ghost._event_wall-26_000
                return super().initiate(input_waiting,defer=defer)

        def stationary(ghost,seen,at):
            # First result exercises the idle expression. The independent
            # initiative must still reach Character during the next body goal.
            if ghost.last_body is not None:
                target=next(x for x in seen["visible"] if x["kind"]=="item")
                return {"intent":"inspect","object":target["id"],"reason":"look_without_dropping_body_goal"}
            return {"intent":"wait","object":"","reason":"no_conflicting_body_goal"}

        with TemporaryDirectory() as tmp:
            folder=Path(tmp)
            (folder/"approved.txt").write_text("sample")
            with Inbox(folder) as box:
                box.register("舞台",folder,["approved.txt"])
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                ghost.runtime.social=.83
                ghost.checkpoint()
            (folder/"input.txt").write_text("ただいま。\n")
            output=io.StringIO()
            with (folder/"input.txt").open() as stream, redirect_stdout(output), \
                 patch("run_akari_independent.Partner",ElapsedDesk), \
                 patch.object(IndependentGhost,"pick",stationary):
                self.assertEqual(asyncio.run(run(folder,os.environ["AKARI_TEST_GODOT"],True,2,
                    TextBrain,desk_project="舞台",desk_stream=stream)),2)
            self.assertNotIn("おかえり。",output.getvalue())
            self.assertNotIn("ねえ、少し話したいな。",output.getvalue())
            self.assertEqual(output.getvalue().count("Character | テキスト表示確認"),2)
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                result=ghost.memory.trend(None,"own_social_expression","daily_desk",ghost._wall)
                self.assertIsNotNone(result)
                self.assertEqual(result["count"],2)
                self.assertEqual(ghost.last_body["verb"],"inspect")
                displayed=ghost.memory.trend(None,"character_text","daily_desk",ghost._wall)
                self.assertEqual(displayed["count"],2)
                self.assertGreater(displayed["positive"],1.9)
                self.assertGreater(result["positive"],.9)
                self.assertLess(ghost.runtime.social,.83)
