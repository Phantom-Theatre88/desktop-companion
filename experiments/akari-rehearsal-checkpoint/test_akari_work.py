import json
import os
from pathlib import Path
import select
import subprocess
import sys
import tempfile
import unittest

HERE=Path(__file__).resolve().parent
DESK=HERE/'nerva/workdesk.py'
APP=HERE/'run_akari_independent.py'

class WorkContract(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base=Path(self.temp.name)
        self.src=self.base/'source';self.src.mkdir()
        self.data=self.base/'data'

    def desk(self,*args):
        return subprocess.run([sys.executable,str(DESK),'--data-dir',str(self.data),*args],
                              check=True,text=True,capture_output=True).stdout.strip()

    def submit(self,question,*names):
        return self.desk('submit','--root',str(self.src),'--question',question,*names)

    def state(self,j):return json.loads(self.desk('status',j))

    def start(self):
        p=subprocess.Popen([sys.executable,str(APP),'--data-dir',str(self.data),'--work-only'],
                           stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True)
        self.addCleanup(self.stop,p)
        return p

    def stop(self,p):
        if p.poll() is None:
            p.terminate()
            try:p.wait(timeout=4)
            except subprocess.TimeoutExpired:p.kill();p.wait(timeout=4)
        if not p.stdout.closed:p.stdout.close()

    def progress(self,p):
        self.assertTrue(select.select([p.stdout],[],[],6)[0],"worker gave no response")
        line=p.stdout.readline().strip()
        self.assertTrue(line.startswith("Work "),line)
        return line.split(" | ",1)[1]

    def test_two_document_review_survives_process_termination(self):
        (self.src/'回路.md').write_text("# テスト資料\n直回路100V は30口。\n音響ブースは別紙。\n",encoding='utf8')
        (self.src/'変更.md').write_text("直回路100V は調整中。\n受付は1階。\n",encoding='utf8')
        j=self.submit("直回路100V","回路.md","変更.md")
        p=self.start()
        self.assertEqual(self.progress(p),'source_verified')
        self.stop(p)
        self.assertEqual(self.state(j)['checked'],1)
        p2=self.start()
        self.assertEqual(self.progress(p2),'source_verified') # resumes at source 2
        self.assertEqual(self.progress(p2),'done')
        self.assertEqual(self.state(j)['checked'],2)
        result=self.desk('result',j)
        self.assertIn("L2: 直回路100V は30口。",result)
        self.assertIn("L1: 直回路100V は調整中。",result)
        self.assertNotIn("受付",result)

    def test_second_request_rechecks_changed_material_before_returning_it(self):
        f=self.src/'工程.txt';f.write_text('搬入は13時。')
        j=self.submit('搬入','工程.txt')
        self.desk('advance')
        f.write_text('搬入は14時。')
        self.assertIn('source_changed',self.desk('advance'))
        self.assertEqual(self.state(j)['checked'],0)
        p=self.start()
        self.assertEqual(self.progress(p),'source_verified')
        self.assertEqual(self.progress(p),'done')
        result=self.desk('result',j)
        self.assertIn('搬入は14時',result)
        self.assertNotIn('13時',result)

    def test_source_link_cannot_read_unapproved_file(self):
        (self.base/'secret.txt').write_text('private data')
        (self.src/'mixed.txt').symlink_to(self.base/'secret.txt')
        j=self.submit('private','mixed.txt')
        self.assertIn('blocked',self.desk('advance'))
        self.assertEqual(self.state(j)['checked'],0)
        self.assertNotIn('private data',json.dumps(self.state(j)))

if __name__=='__main__':unittest.main(verbosity=2)
