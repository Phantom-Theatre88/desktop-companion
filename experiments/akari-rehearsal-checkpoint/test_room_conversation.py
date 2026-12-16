import tempfile
import unittest
from contextlib import closing
from pathlib import Path

from akari_desk import Partner, room_experience_for_talk
from run_akari_independent import IndependentGhost


class RoomConversation(unittest.TestCase):
    def test_initiative_prompt_is_not_a_work_command(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                desk=Partner(folder,None,ghost)
                intent={"reason":"want_to_connect","heart":{"social":.63},"tone":"gentle"}
                prompt=desk.exchange_prompt({"ghost_initiative":intent})
                self.assertIn("これはKimの質問への返事ではありません",prompt)
                self.assertIn('"social": 0.63',prompt)
                self.assertIn("silent",prompt)
                self.assertNotIn("draft_requested",prompt)
                self.assertNotIn("approved_files",prompt)

    def test_current_room_effect_not_work_data_or_prior_directive(self):
        scene={"place":"akari-bedroom-v01","visible":[
            {"id":"surface-1","kind":"surface","visibility":"visible","identity":"private label"},
            {"id":"stale","kind":"surface","visibility":"hidden","identity":"private label"}],
            "scene_awareness":{"sampled_floor":[{"state":"visible_floor"},{"state":"occluded"}]}}
        past={"place":scene["place"],"choice_source":"brain_ghost",
              "intent_effect":{"target":"surface-1","intended":"see_target","eyes":True,"state":"not_achieved"},
              "evidence":{"intervention":"none_reported"},"purpose":"not for sharing"}
        expected={"visible_unidentified_surfaces":1,"some_floor_visible":True,
                  "some_ground_out_of_view":True,
                  "previous_own_look":"moved_eyes_but_did_not_get_a_direct_view"}
        self.assertEqual(room_experience_for_talk(scene,past),expected)
        for unusable in ({**past,"place":"test-room"}, {**past,"intent_handoff":{"kim_request":"private"}},
                         {**past,"evidence":{"intervention":"safety_interlock"}}):
            self.assertNotIn("previous_own_look",room_experience_for_talk(scene,unusable))
        with tempfile.TemporaryDirectory() as d:
            ghost=IndependentGhost(Path(d)/"ghost.sqlite3")
            with closing(ghost.memory):
                ghost.last_scene=scene
                ghost.last_body=past
                desk=Partner(d,None,ghost)
                captured=[]
                desk.call=lambda packet: captured.append(packet) or {"op":"ask","file":0,"field":"","reply":"ちょっと話していい？"}
                desk.social.initiative=lambda **_:None
                self.assertIsNone(desk.initiate(defer=True))
                self.assertEqual(captured,[])
                desk.social.initiative=lambda **_:{"reason":"want_to_connect","heart":{"social":.6}}
                text,intent=desk.initiate(defer=True)
                self.assertEqual(intent["lived_room"],expected)
                self.assertEqual(captured,[{"ghost_initiative":intent}])
                self.assertEqual(text,"ちょっと話していい？")

    def test_no_scope_only_talk_and_real_contact(self):
        with tempfile.TemporaryDirectory() as d:
            folder=Path(d)
            ghost=IndependentGhost(folder/"ghost.sqlite3")
            with closing(ghost.memory):
                desk=Partner(folder,None,ghost)
                seen=[]
                def model(packet):
                    seen.append(packet)
                    if len(seen)==1:return {"op":"draft","file":4,"field":"x","reply":"do not execute"}
                    return {"op":"answer","file":0,"field":"","reply":"おかえり。"}
                desk.call=model
                self.assertIsNone(desk._partner_seen_at)
                self.assertIsNone(desk.room_conversation("ただいま"))
                self.assertIsNotNone(desk._partner_seen_at)
                result=desk.room_conversation("何してた？")
                self.assertEqual(result,{"text":"おかえり。"})
                self.assertTrue(all(x["approved_files"]==[] and "heart" in x for x in seen))
                self.assertFalse((folder/"brain-partner.sqlite3").exists())
