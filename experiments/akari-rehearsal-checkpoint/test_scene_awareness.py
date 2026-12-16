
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

