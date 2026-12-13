import io
import json
import unittest
from contextlib import closing, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from akari_desk import Partner, RestartableGhost, read_input
from nerva.conversation import Inbox
from test_akari_desk import BrainTransport


class GhostInitiativeTest(unittest.TestCase):
    def test_real_desk_idle_without_work_notice(self):
        with TemporaryDirectory() as base:
            folder=Path(base)
            (folder/"sample.txt").write_text("synthetic")
            with Inbox(folder) as box:
                box.register("舞台",folder,["sample.txt"])
            ghost=RestartableGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                t=ghost._event_wall
                brain=BrainTransport([("answer",0,"","うん。"),("answer",0,"","うん。"),
                                      ("answer",0,"","ねえ、ちょっと話してもいい？")])
                desk=Partner(folder,brain,ghost)
                self.assertIsNone(desk.initiate())
                with patch("nerva.desk_ghost.wall_ms",return_value=t):
                    desk.turn("舞台","こんにちは")
                with patch("nerva.desk_ghost.wall_ms",return_value=t+32_000):
                    desk.turn("舞台","少し戻ったよ")
                with patch("nerva.desk_ghost.wall_ms",return_value=t+62_000):
                    stdin=io.StringIO("どうしたの？\n")
                    output=io.StringIO()
                    with patch("akari_desk.sys.stdin",stdin), patch.object(stdin,"isatty",return_value=True), \
                         patch("akari_desk.io_select.select",side_effect=[([],[],[]),([],[],[]),([],[],[]),([stdin],[],[])]), \
                         redirect_stdout(output):
                        self.assertEqual(read_input(desk,"舞台").strip(),"どうしたの？")
                    self.assertIn("AKARI > ねえ、ちょっと話してもいい？",output.getvalue())
                    self.assertNotIn("資料の更新",output.getvalue())
                    packet=json.loads(brain.prompts[-1].split("\n")[-3].split("<end_of_turn>",1)[0])
                    self.assertEqual(set(packet),{"ghost_initiative"})
                    self.assertGreater(packet["ghost_initiative"]["heart"]["social"],.57)
                    self.assertIsNone(desk.initiate())
            restarted=RestartableGhost(folder/"ghost.sqlite3",at_ms=t+63_000)
            with closing(restarted.memory):
                new=Partner(folder,BrainTransport([]),restarted)
                self.assertEqual(restarted.memory.db.execute(
                    "SELECT last_spoke FROM desk_social_clock WHERE id=1").fetchone()[0],t+62_000)
                restarted.runtime.social=.9
                new._partner_seen_at=t+65_000
                with patch("nerva.desk_ghost.wall_ms",return_value=t+89_000):
                    self.assertIsNone(new.initiate())

    def test_high_affection_alone_or_low_comfort_is_not_an_invitation(self):
        with TemporaryDirectory() as base:
            folder=Path(base)
            ghost=RestartableGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                desk=Partner(folder,BrainTransport([]),ghost)
                desk._partner_seen_at=ghost._event_wall-22_000
                ghost.runtime.affection=.95
                ghost.runtime.social=.20
                self.assertIsNone(desk.initiate())
                ghost.runtime.social=.90
                ghost.runtime.comfort=.19
                self.assertIsNone(desk.initiate())
                ghost.runtime.comfort=.75
                ghost.runtime.sleepiness=.67
                self.assertIsNone(desk.initiate())
                ghost.runtime.sleepiness=.12
                self.assertIsNone(desk.initiate(lambda:True))
                (folder/"STOP").touch()
                self.assertIsNone(desk.initiate())
