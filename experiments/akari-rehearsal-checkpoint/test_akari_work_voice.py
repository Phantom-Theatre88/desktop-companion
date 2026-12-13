import asyncio
import json
import math
import os
from pathlib import Path
import struct
import tempfile
import unittest
import wave

from nerva.conversation import Inbox
from nerva.workdesk import WorkDesk
from nerva.work_voice import claim, clear_interrupted, digest, new_request, observed, prepare_next
from test_akari_independent import BrainDouble
from run_akari_independent import IndependentGhost, run


class TestWorkVoice(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder=Path(self.tmp.name)
        self.source=self.folder/'工程.txt'
        self.source.write_text('搬入は14時\n',encoding='utf-8')
        with Inbox(self.folder) as inbox:
            inbox.register('劇場',self.folder,['工程.txt'])
            self.work=inbox.say('劇場','工程.txtの搬入時刻を教えて')
            desk=WorkDesk(self.folder)
            try:
                desk.submit(self.folder,'搬入',['工程.txt'],job_id=self.work)
                desk.step()
                desk.step()
            finally:
                desk.close()
            inbox.finish(self.work,'accepted', 'accepted')
            self.rid=new_request(inbox,self.work)

    def test_source_changed_is_not_spoken(self):
        self.source.write_text('搬入は15時\n',encoding='utf-8')
        with Inbox(self.folder) as inbox:
            self.assertIsNone(prepare_next(inbox,self.folder,{},lambda *a:self.fail('stale audio')))
            self.assertEqual(inbox.db.execute('SELECT state FROM speech_outbox').fetchone()[0],'source_changed')

    def test_interruption_never_auto_replays(self):
        with Inbox(self.folder) as inbox:
            self.assertEqual(claim(inbox)['id'],self.rid)
        with Inbox(self.folder) as inbox:
            clear_interrupted(inbox)
            self.assertIsNone(claim(inbox))
            self.assertEqual(inbox.db.execute('SELECT state FROM speech_outbox').fetchone()[0],'interrupted')

    def test_fact_digest_and_mouth_result_are_distinct(self):
        with Inbox(self.folder) as inbox:
            _,packet,media,expected=prepare_next(inbox,self.folder,{'tone':'gentle','gesture':'consider'},
                lambda _,p:{'state':'ready','text_sha256':digest(json.loads(p[0]['canonical_facts'])[0]['statement'])})
        canonical=packet['canonical_facts']
        self.assertIn('搬入は14時',canonical)
        for state,sha,peaks,end,expect in [
            ('completed',digest('tampered'),[.3],[0],'unverified'),
            ('playing',digest(canonical),[.3],[0],'audio_unverified'),
            ('completed',digest(canonical),[0],[0],'mouth_unverified'),
            ('completed',digest(canonical),[.3],[0],'played'),
        ]:
            out={'fact_receipts':[{'request_id':self.rid,'observed_sha256':sha,'tone':'gentle','gesture':'consider'}],
                 'speech_playback':{'state':state,'text_sha256':expected,'peak_weights':peaks+[0]*4,'end_weights':end+[0]*4}}
            self.assertEqual(observed(out,packet,expected,media),expect)

    @unittest.skipUnless(os.environ.get('AKARI_TEST_GODOT') and
        (Path(__file__).parent/'assets'/'pixiv-baseline.vrm').is_file(),'requires Godot and a public avatar')
    def test_verified_excerpt_reaches_real_godot_mouth(self):
        class StillBrain(BrainDouble):
            def form_purpose(self,packet):
                return {'verb':'wait','target':'','purpose':'Stay at the desk'}
        g=IndependentGhost(self.folder/'ghost.sqlite3')
        g.runtime.curiosity=.10
        g.runtime.sleepiness=.0
        g.checkpoint(at_ms=g._wall)
        g.memory.close()
        captures=[]
        def waveform(folder,packets):
            p=packets[0]
            (fact,)=json.loads(p['canonical_facts'])
            captures.append(fact['statement'])
            name='speech-'+p['id']+'.wav'
            with wave.open(str(folder/name),'wb') as w:
                w.setparams((1,2,22050,0,'NONE',''))
                w.writeframes(b''.join(struct.pack('<h',int(500*math.sin(n*.2))) for n in range(11025)))
            return {'state':'ready','file':name,'duration':.5,'hop':.01,
                    'weights':[[0]*5]*4+[[.63,0,0,0,0]]*35+[[0]*5]*12,
                    'text_sha256':digest(fact['statement'])}
        self.assertEqual(asyncio.run(run(self.folder,os.environ['AKARI_TEST_GODOT'],True,2,StillBrain,waveform)),2)
        self.assertEqual(len(captures),1)
        self.assertIn('工程.txt、1行目。搬入は14時',captures[0])
        with Inbox(self.folder) as inbox:
            self.assertEqual(inbox.db.execute('SELECT state FROM speech_outbox').fetchone()[0],'played')
        self.assertEqual(list(self.folder.rglob('speech-*.wav')),[])

if __name__=='__main__':unittest.main()
