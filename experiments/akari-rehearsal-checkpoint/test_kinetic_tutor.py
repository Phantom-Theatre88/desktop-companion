from pathlib import Path
import random
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from nerva.kinetic_tutor import CAP,CHANNELS,INDICES,Tutor,factor,installed_tutor,lesson
from nerva.whole_body import WholeBody

class KineticTutorTest(unittest.TestCase):
    def test_lesson_reads_joint_deltas_not_root_translation_or_absolute_pose(self):
        with tempfile.TemporaryDirectory() as d:
            a,b=[Path(d)/f"9_{i:02d}.amc" for i in (1,2)]
            def write(path,root,shift):
                lines=[":FULLY-SPECIFIED",":DEGREES"]
                for i in range(180):
                    lines += [str(i+1),f"root {root*i} 0 0 0 0 0"]
                    lines += [f"{k} {(i//12)%6*(j+1)+shift}" for j,k in enumerate(CHANNELS)]
                path.write_text("\n".join(lines))
            write(a,1,0)
            write(b,20,0)
            one=lesson([a,b])
            write(a,200,15)
            write(b,-100,12)
            two=lesson([a,b])
            self.assertEqual(one["covariance"],two["covariance"])
            self.assertNotEqual(one["sources"][0]["sha256"],two["sources"][0]["sha256"])

    def test_installed_variation_draws_continuous_and_does_not_write_experience(self):
        tutor=installed_tutor()
        self.assertIsInstance(tutor,Tutor)
        with sqlite3.connect(":memory:") as db:
            body=WholeBody(db,random.Random(10))
            samples=[body.explore() for _ in range(320)]
            self.assertTrue(all(abs(x)<=CAP for row in samples for x in row))
            guided=[x for x in samples if sum(abs(x[i])>0 for i in INDICES)>3]
            self.assertGreater(len(set(map(tuple,guided))),140)
            self.assertEqual(body.count(),0)
            self.assertFalse(body.observe("v",[.05]*14,{"input_count":14,"intervened":True},True)["saved"])
            self.assertEqual(body.count(),0)

    def test_malformed_training_metadata_cannot_forge_experience(self):
        with self.assertRaises(ValueError):
            factor([[0]*6]*6)
        with self.assertRaises(ValueError):
            Tutor({"version":1,"channels":list(reversed(CHANNELS)),"covariance":[]})
        with sqlite3.connect(":memory:") as db, patch("nerva.whole_body.installed_tutor",return_value=None):
            body=WholeBody(db,random.Random(7))
            self.assertTrue(all(sum(x!=0 for x in body.explore())==3 for _ in range(8)))
