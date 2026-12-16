from subprocess import CompletedProcess
import unittest
from unittest.mock import patch

from nerva import notion_memory as nm

LOCK="11111111-1111-1111-1111-111111111111"
NOTES="22222222-2222-2222-2222-222222222222"
BLOCK="33333333-3333-3333-3333-333333333333"


class NotionTransportTest(unittest.TestCase):
    @patch.dict(nm.os.environ, {}, clear=True)
    @patch.object(nm.sys, "platform", "darwin")
    def test_keychain_roles_are_distinct_and_secret_not_in_arguments(self):
        with patch.object(nm.subprocess,"run",return_value=CompletedProcess([],0,"synthetic-secret\n","")) as cmd:
            self.assertEqual(nm.notion_token(),"synthetic-secret")
            self.assertIn("net.akari.notion.read",cmd.call_args.args[0])
            self.assertEqual(nm.notion_token(writing=True),"synthetic-secret")
            self.assertIn("net.akari.notion.write",cmd.call_args.args[0])
            self.assertNotIn("synthetic-secret",cmd.call_args.args[0])
        with patch.object(nm.subprocess,"run",return_value=CompletedProcess([],44,"","not found")):
            with self.assertRaises(nm.MemoryUnavailable):
                nm.notion_token(writing=True)

    def test_appended_note_requires_a_separate_read_on_the_correct_page(self):
        class Transport(nm.NotionMemory):
            def __init__(self, parent):
                self.parent=parent
                self.calls=[]
            def request(self,path,payload=None):
                self.calls.append((path,payload is not None))
                if payload is not None:
                    self.note=payload["children"][0]["paragraph"]["rich_text"][0]["text"]["content"]
                row={"id":BLOCK,"type":"paragraph","parent":{"type":"page_id","page_id":self.parent},
                     "paragraph":{"rich_text":[{"plain_text":self.note}]}}
                return {"results":[row]} if payload is not None else row
        local=Transport(NOTES)
        self.assertEqual(local.remember((LOCK,"LOCK",NOTES),"次の仕事"),nm.page_url(NOTES))
        self.assertEqual(local.calls,[(f"blocks/{NOTES}/children",True),(f"blocks/{BLOCK}",False)])
        mismatch=Transport(LOCK)
        with self.assertRaisesRegex(nm.MemoryUnavailable,"再送せず"):
            mismatch.remember((LOCK,"LOCK",NOTES),"次の仕事")
        self.assertEqual(sum(write for _,write in mismatch.calls),1)
