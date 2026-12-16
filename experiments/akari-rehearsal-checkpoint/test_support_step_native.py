"""Real Godot/rigger regression. Stub only language inference, never motion."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from nerva.conversation import Inbox
from run_akari_independent import accept, run
from test_akari_independent import BrainDouble

class StepNative(unittest.IsolatedAsyncioTestCase):
    @unittest.skipUnless(os.environ.get("AKARI_TEST_GODOT"),"requires real Godot")
    async def test_one_forward_then_one_back_without_support_slide(self):
        class Input(BrainDouble):
            def request(self,path,payload,timeout):
                prompt=payload["prompt"]
                test="後ろに一歩だけ" in prompt
                return {"content":json.dumps({"translation":"Take one step "+("backward" if test else "forward")})}
        observed=[]
        def witness(ghost,actual,command):
            result=accept(ghost,actual,command)
            measured=json.loads(ghost.memory.db.execute(
                "SELECT payload FROM independent_outcome WHERE slot=1").fetchone()[0])
            self.assertEqual(measured["intent_effect"],result["intent_effect"])
            observed.append(result["intent_effect"])
            return result
        with TemporaryDirectory() as root:
            folder=Path(root)
            (folder/"approved.txt").write_text("Local avatar regression\n")
            (folder/"input.txt").write_text(":体 前に一歩だけ踏み出して。\n:体 後ろに一歩だけ下がって。\n")
            with Inbox(folder) as box:
                box.register("身体確認",folder,["approved.txt"])
            with (folder/"input.txt").open() as inp, patch("run_akari_independent.accept",witness):
                self.assertEqual(await run(folder,os.environ["AKARI_TEST_GODOT"],True,2,Input,
                                           desk_project="身体確認",desk_stream=inp),2)
        for report,direction in zip(observed,("forward","back")):
            self.assertEqual(report["direction"],direction)
            self.assertEqual(report["state"],"achieved",report)
            self.assertGreater(report["hip_advance_m"],.018)
            self.assertGreater(report["whole_foot_clearance_m"][report["swing_foot"]],.025)
            self.assertLess(report["support_drift_m"],.010)
