"""A directed request must travel through the same Ghost, not the autonomous prompt."""
import json
import unittest

from nerva.open_intent import bind, formulate_body_request
from nerva.ollama_local import schema_for

VISIBLE=[{"id":"surface-4","visibility":"visible"}]

class TranslationWitness:
    def __init__(self, translation):
        self.translation=translation
        self.prompt=None

    def request(self, path, payload, timeout):
        self.prompt=payload["prompt"]
        fields=schema_for(payload["grammar"])["properties"]
        assert list(fields)==["translation"]
        return {"content":json.dumps({"translation":self.translation})}

class DirectBodyRequest(unittest.TestCase):
    def test_request_and_measured_result_reach_the_brain(self):
        brain=TranslationWitness("Raise your right toe slightly.")
        request="右のつま先を少し上げて。"
        intent=formulate_body_request(brain,{"visible":VISIBLE,"previous_body":{
            "world_status":"blocked","intent_effect":{"state":"blocked"}}},request)
        self.assertIn(request,brain.prompt)
        self.assertIn('"last_measured_status": "blocked"',brain.prompt)
        self.assertNotIn("No one has asked",brain.prompt)
        decision,status=bind(intent,VISIBLE,True)
        self.assertEqual(status,"dispatched")
        self.assertEqual(decision["endpoint_effect"],{"part":"rightToes","direction":"up"})
        self.assertEqual(bind(intent,VISIBLE,False),(None,"body_not_available"))
        self.assertEqual(intent.receipt(status)["kim_request"],request)

    def test_cannot_remove_condition_or_negation_in_translation(self):
        for request in ("危なくなければ右手を前に出して。","右手を前に出さないで。",
                        "左手を前に出して。触らないで。"):
            with self.subTest(request=request):
                intent=formulate_body_request(TranslationWitness("Extend your right hand forward."),{},request)
                self.assertEqual(bind(intent,VISIBLE,True),(None,"request_condition_unverified"))

    def test_one_step_is_a_goal_without_selected_foot_route_or_pose(self):
        model=TranslationWitness("Take just one step forward.")
        command,status=bind(formulate_body_request(model,{},"前に一歩だけ踏み出して。"),VISIBLE,True)
        self.assertEqual(status,"dispatched")
        self.assertEqual(command["step_goal"],{"count":1,"direction":"forward"})
        self.assertEqual(set(command),{"intent","object","purpose","step_goal"})
        autonomous=formulate_body_request(model,{},"前に一歩だけ踏み出して。")
        from dataclasses import replace
        self.assertEqual(bind(replace(autonomous,request=None),VISIBLE,True),(None,"method_not_supported"))

    def test_unseen_and_unsupported_are_not_substituted(self):
        for translation, expected in (("Look at surface-19.","target_not_observed"),
                                      ("Jump over the desk.","method_not_supported")):
            intent=formulate_body_request(TranslationWitness(translation),{},"この指示を実行して。")
            self.assertEqual(bind(intent,VISIBLE,True),(None,expected))
