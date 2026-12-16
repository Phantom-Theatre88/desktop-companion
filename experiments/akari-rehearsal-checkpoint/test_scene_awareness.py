
import json
import unittest
from nerva.scene_awareness import snapshot, read_scene


class TestSceneAwareness(unittest.TestCase):
    def setUp(self):
        self.seen={"place":"space","step":7,"visible":[{"id":"visible-item","kind":"item",
                    "relative_m":[-.4,.3,.9],"meaning_unknown":True,"identity":"must not reach Brain"}]}
        self.samples={"cells":[{"bearing_deg":0,"range_m":.9,"state":"occluded","occluder_m":.3},
                               {"bearing_deg":75,"range_m":.9,"state":"outside_view"},
                               {"bearing_deg":-20,"range_m":.9,"state":"visible_floor"}]}

    def test_snapshot_keeps_only_observed_identity_and_separates_limits(self):
        s=snapshot(self.seen,self.samples)
        self.assertIsNone(s["visible_entities"][0]["known_identity"])
        self.assertTrue(s["perception_limits"]["floor_is_not_route_clearance"])
        self.assertEqual(s["sampled_floor"][0]["occluder_m"],.3)
        self.assertEqual(s["sampled_floor"][1]["state"],"outside_view")

    def test_reader_cannot_use_occluded_space_as_seen(self):
        s=snapshot(self.seen,self.samples)
        class Model:
            def request(self,*args,**kwargs):
                return {"content":json.dumps({"visible":"blocked_view","unknown":"outside_view"})}
        self.assertEqual(read_scene(Model(),s)["reason"],"scene_evidence_invalid")

    def test_evidence_uses_current_frame_and_never_invents_hidden_identity(self):
        s=snapshot(self.seen,self.samples)
        class Model:
            def request(self,path,opts,**kwargs):
                self.refs=opts["scene_refs"]
                return {"content":json.dumps({"visible":"V1","unknown":"blocked_view"})}
        m=Model()
        r=read_scene(m,s)
        self.assertEqual(r["state"],"grounded_reading")
        self.assertEqual(r["cited_seen"]["V1"]["entity_id"],"visible-item")
        self.assertEqual(r["cited_unknown"]["blocked_view"]["space"],"occluded")
        self.assertEqual(m.refs["visible"],["V1","floor_seen"])
        self.assertNotIn("route",r)
        self.seen["visible"]=[]
        self.assertEqual(read_scene(m,snapshot(self.seen,self.samples))["state"],"unconfirmed")

    def test_no_unknown_card_does_not_convert_missing_evidence_to_success(self):
        s=snapshot(self.seen,{"cells":[]})
        class Model:
            def request(self,*args,**kwargs):
                return {"content":json.dumps({"visible":"V1","unknown":None})}
        self.assertEqual(read_scene(Model(),s)["state"],"incomplete_reading")


from nerva.scene_awareness import SceneTracks


class TestSceneTrackContinuity(unittest.TestCase):
    def test_lost_then_reacquired_uses_new_position_not_last_seen(self):
        tracks=SceneTracks()
        person={"id":"person-a","kind":"person","relative_m":[0,0,1]}
        def obs(step,visible,place="A"):
            return tracks.update({"step":step,"place":place,"visible":visible})
        self.assertEqual(obs(1,[person])["current"][0]["current_relative_m"],[0,0,1])
        hidden=obs(2,[{**person,"visibility":"occluded","relative_m":[9,9,9]}])
        self.assertEqual(hidden["current"],[])
        self.assertIsNone(hidden["last_seen_only"][0]["current_relative_m"])
        self.assertEqual(hidden["last_seen_only"][0]["relative_m_at_previous_observation_not_current"],[0,0,1])
        found=obs(3,[{**person,"relative_m":[1,0,2]}])
        self.assertEqual(found["last_seen_only"],[])
        self.assertEqual(found["current"][0]["current_relative_m"],[1,0,2])
        self.assertTrue(found["current"][0]["same_scene_handle_seen_before"])
        self.assertEqual(obs(4,[],"B")["last_seen_only"],[])

