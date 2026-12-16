import sqlite3
import unittest
from types import SimpleNamespace
from nerva.object_attunement import SurfaceAppraisal

class RoomAppraisalTest(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.appraisal=SurfaceAppraisal(self.db)
        self.room={"place":"akari-bedroom-v01","step":0,"visible":[
            {"id":"surface-1","kind":"surface","visibility":"visible"},
            {"id":"surface-2","kind":"surface","visibility":"visible"},
            {"id":"surface-3","kind":"surface","visibility":"occluded"},
            {"id":"surface-4","kind":"item","visibility":"visible"}]}

    @staticmethod
    def heart(action="idle"):
        return SimpleNamespace(action=action,curiosity=.65,attention=.5,sleepiness=.18,comfort=.5)

    def test_same_room_first_seen_then_recalled_without_new_drive(self):
        self.assertEqual(self.appraisal.look(self.room,self.heart("sleep")),[])
        first=self.heart()
        result=self.appraisal.look(self.room,first)
        self.assertEqual(result,[{"target":"surface-1","appraisal":"newly_noticed"},
                                 {"target":"surface-2","appraisal":"newly_noticed"}])
        self.assertAlmostEqual(first.curiosity,.65+.10*.82*.85)
        same_observations_new_process=self.heart()
        resp=SurfaceAppraisal(self.db).look(self.room,same_observations_new_process)
        self.assertTrue(all(row["appraisal"]=="seen_before_not_examined" for row in resp))
        self.assertEqual(same_observations_new_process.curiosity,.65)
        self.assertEqual(self.appraisal.look({**self.room,"place":"other-room"},first),[])

    def test_only_matched_verified_own_result_updates_familiarity(self):
        self.appraisal.look(self.room,self.heart())
        command={"choice_source":"brain_ghost","step":0,"object":"surface-1"}
        effect={"intended":"see_target","target":"surface-1","state":"achieved"}
        for altered in ({**effect,"target":"surface-2"},{**effect,"state":"not_achieved"}):
            self.assertFalse(self.appraisal.confirm(self.room,command,altered,"none_reported"))
        self.assertFalse(self.appraisal.confirm(self.room,command,effect,"safety_interlock"))
        self.assertFalse(self.appraisal.confirm(self.room,{**command,"intent_handoff":{"kim_request":"fixture"}},effect,"none_reported"))
        self.assertTrue(self.appraisal.confirm(self.room,command,effect,"none_reported"))
        result=self.appraisal.look(self.room,self.heart())
        self.assertEqual(result[0]["appraisal"],"previously_examined")
        self.assertEqual(result[1]["appraisal"],"seen_before_not_examined")
