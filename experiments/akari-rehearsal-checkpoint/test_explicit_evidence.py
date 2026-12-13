from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from nerva.explicit_evidence import named_snapshot


class NamedEvidenceTest(unittest.TestCase):
    def test_explicit_source_only_and_no_partial_claim(self):
        with TemporaryDirectory() as root:
            p=Path(root).resolve()
            (p/"basis.txt").write_text("搬入：15時\n集合場所：舞台袖\n")
            (p/"unrelated.txt").write_text("別件")
            allow=["basis.txt","unrelated.txt"]
            named={"basis.txt"}
            def observe(message,check=True):
                return named_snapshot(p,allow,named,message,drafting=False,requested_check=check)
            evidence=observe("basis.txtの搬入と集合場所を確認して")
            self.assertEqual(len(evidence),1)
            self.assertEqual(evidence[0][0]["rows"],[(1,"搬入：15時"),(2,"集合場所：舞台袖")])
            for message in ["basis.txtは確認しないで","basis.txtとunapproved.txtを確認して"]:
                self.assertEqual(observe(message),[])
            self.assertEqual(observe("basis.txt",False),[])
            (p/"basis.txt").write_text("長"*1200)
            self.assertEqual(observe("basis.txtを確認して"),[])
