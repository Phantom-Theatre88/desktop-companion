
import unittest
from nerva.open_intent import bind, OwnIntent


class Reconsideration(unittest.TestCase):
    def test_model_can_resume_only_same_currently_witnessed_speaker(self):
        a={"id":"person-one","visibility":"visible","kind":"person","call_binding":"same_text_sender"}
        b={**a,"id":"person-two"}
        decision=OwnIntent("I still want to meet the person I was talking with", "Approach person-one")
        unknown={"current_speaker_ref":None,"target_previous":"person-one"}
        current={**unknown,"current_speaker_ref":"person-one"}
        self.assertIsNone(bind(decision,[b],True,continuation=unknown)[0])
        self.assertIsNone(bind(OwnIntent("Meet them","Approach person-two"),[b],True,
                               continuation=current)[0])
        self.assertEqual(bind(decision,[a],True,continuation=current)[0]["object"],"person-one")
        self.assertIsNone(bind(decision,[{**a,"visibility":"occluded"}],True,continuation=current)[0])
        self.assertEqual(bind(OwnIntent("I will wait for a clearer sign","Wait"),[b],True,
                              continuation=unknown)[0]["intent"],"wait")


    def test_old_instruction_is_not_forwarded_as_a_new_instruction(self):
        from nerva.open_intent import formulate
        class LocalBrain:
            def request(self,_,packet,timeout):
                prompt=packet["prompt"]
                assert "OLD-SENTENCE-NOT-FOR-REPLAY" not in prompt
                assert "speaker_lost" in prompt and '"current_speaker_ref": null' in prompt
                return {"content":'{"purpose":"I want to see what changed", "method":null}'}
        decision=formulate(LocalBrain(),{
            "previous_body":{"world_status":"speaker_speaker_lost",
                             "intent_handoff":{"method":"OLD-SENTENCE-NOT-FOR-REPLAY"}},
            "interrupted_goal":{"target_previous":"person-one","current_speaker_ref":None}})
        self.assertTrue(decision.valid)
        self.assertIsNone(decision.method)
