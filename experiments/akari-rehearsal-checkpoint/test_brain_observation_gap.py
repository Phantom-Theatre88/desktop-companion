import json
import unittest
from nerva.self_direction import observation_gap,propose

class Engine:
    def __init__(self,*choices):self.choices=iter(choices);self.prompts=[]
    def request(self, path, obj, timeout):
        self.prompts.append(obj["prompt"])
        return {"content":json.dumps(next(self.choices))}

def pick(verb,target="",purpose="reason"):
    return dict(verb=verb,target=target,purpose=purpose)

def sample():
    return dict(body_heading_deg=0,visible=[{"id":"seen"}],view_history=[
        dict(object="seen",looks_from_same_view=2,status="no_new_visual_evidence",
             previous_unresolved="marks_still_out_of_range")])

class ObservationGapTest(unittest.TestCase):
    def test_reconsider_can_pause_or_move_without_script(self):
        for response in (pick("wait"),pick("change_view")):
            engine=Engine(pick("inspect","seen"),response)
            self.assertEqual(propose(engine,sample()),response)
            self.assertEqual(len(engine.prompts),2)
            self.assertIn("marks_still_out_of_range",engine.prompts[0])
            self.assertIn("unexecuted_proposal",engine.prompts[1])

    def test_no_retry_if_a_pause_renewed_view_or_no_visible_subject(self):
        engine=Engine(pick("wait"))
        self.assertEqual(propose(engine,sample())["verb"],"wait")
        self.assertEqual(len(engine.prompts),1)
        packet=sample();packet["view_history"][0]["status"]="current_view_differs"
        self.assertEqual(observation_gap(packet),[])
        packet=sample();packet["visible"]=[]
        self.assertEqual(observation_gap(packet),[])
