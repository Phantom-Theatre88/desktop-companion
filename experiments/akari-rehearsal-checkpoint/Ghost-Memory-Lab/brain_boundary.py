"""Local Brain↔Ghost port. A Brain can answer a question, not give the body orders."""
import asyncio, hashlib, hmac, json, secrets, time
from websockets.asyncio.server import serve
from websockets.exceptions import ConnectionClosed

def canonical(o):
    return json.dumps(o,ensure_ascii=False,sort_keys=True,separators=(',',':'))

def digest(o):
    return hashlib.sha256(canonical(o).encode()).hexdigest()

def expression_style(heart):
    """Ghost owns presentation. No statement text enters this calculation."""
    mood=heart.mood
    gesture='consider' if heart.comfort<.49 or mood<.43 else ('open' if mood>.68 else 'acknowledge')
    return {'tone':'gentle' if mood<.43 else ('bright' if mood>.68 else 'neutral'),
            'mood':mood,'gesture':gesture,'actor':'ghost'}

def wall():
    return time.time_ns()//1_000_000

DDL="""
CREATE TABLE IF NOT EXISTS brain_exchange(
 id TEXT PRIMARY KEY, subject TEXT NOT NULL, question TEXT NOT NULL,
 created INTEGER NOT NULL, deadline INTEGER NOT NULL, digest TEXT,
 facts TEXT, state TEXT NOT NULL
);
"""
class BrainPort:
    def __init__(self, ghost, *, key=None, authoritative_peer="local_brain"):
        self.ghost=ghost
        self.db=ghost.memory.db
        self.db.executescript(DDL)
        self.db.execute("UPDATE brain_exchange SET state='expired' WHERE state='queued' AND deadline<?",(wall(),))
        self.db.commit()
        self.token=key or secrets.token_urlsafe(24)
        self.peer=authoritative_peer
        self.connection=None
        self.changed=asyncio.Event()
        self.stats={'connections':0,'disconnects':0,'accepted':0,'rejected':0}
    @property
    def connected(self):return self.connection is not None
    def ask(self,subject,question,*,ttl_ms=45_000):
        if not subject or not question or len(subject)>140 or len(question)>1200:raise ValueError('bad Brain question')
        now=wall()
        with self.db:
            self.db.execute("UPDATE brain_exchange SET state='expired' WHERE deadline<? AND state='queued'",(now,))
            row=self.db.execute("SELECT id,state FROM brain_exchange WHERE subject=? AND state IN ('queued','answered','delivered') ORDER BY created DESC LIMIT 1",(subject,)).fetchone()
            if row:return None if row['state']=='delivered' else row['id']
            rid=secrets.token_hex(12)
            self.db.execute("INSERT INTO brain_exchange VALUES(?,?,?,?,?,NULL,NULL,'queued')",(rid,subject,question,now,now+ttl_ms))
        self.changed.set()
        return rid
    def result(self,rid):
        row=self.db.execute("SELECT state,facts,digest FROM brain_exchange WHERE id=?",(rid,)).fetchone()
        if not row or row['state']!='answered':return None
        facts=json.loads(row['facts'])
        if not hmac.compare_digest(row['digest'],digest(facts)):raise ValueError('stored Brain fact integrity mismatch')
        return {'request_id':rid,'brain_facts':facts,'facts_sha256':row['digest'],
                'source_role':'brain','expression':expression_style(self.ghost.heart.snapshot())}
    def mark_delivered(self,rid):
        with self.db:self.db.execute("UPDATE brain_exchange SET state='delivered' WHERE id=? AND state='answered'",(rid,))
    def _queued(self):
        return self.db.execute("SELECT id,question,deadline FROM brain_exchange WHERE state='queued' AND deadline>=? ORDER BY created,id",(wall(),)).fetchall()
    def _accept(self,msg):
        if not isinstance(msg,dict) or set(msg)!={'type','request_id','facts'} or msg['type']!='brain.answer':
            return 'bad_envelope'
        if not isinstance(msg['request_id'],str) or len(msg['request_id'])!=24:return 'bad_id'
        fs=msg['facts']
        if not isinstance(fs,list) or not 1<=len(fs)<=8:return 'bad_facts'
        for f in fs:
            if not isinstance(f,dict) or set(f)!={'statement','source'}:return 'bad_fact_shape'
            if not all(isinstance(f[k],str) and 0<len(f[k].strip())<=1000 for k in f):return 'bad_fact_value'
        row=self.db.execute("SELECT state,deadline FROM brain_exchange WHERE id=?",(msg['request_id'],)).fetchone()
        if row is None:return 'unknown_id'
        if row['state'] in ('answered','delivered'):return 'already_answered'
        if row['state']!='queued' or row['deadline']<wall():return 'expired'
        with self.db:
            changed=self.db.execute("UPDATE brain_exchange SET facts=?,digest=?,state='answered' WHERE id=? AND state='queued'",
                                    (canonical(fs),digest(fs),msg['request_id'])).rowcount
            if changed!=1:return 'already_answered'
        return 'accepted'
    async def _peer(self,ws):
        try:
            first=json.loads(await asyncio.wait_for(ws.recv(),4))
            if not isinstance(first,dict) or set(first)!={'type','token'} or first['type']!='brain.hello' or not isinstance(first['token'],str) or not hmac.compare_digest(first['token'],self.token):
                await ws.close(code=1008,reason='local authorization required');return
            if self.connection:
                await ws.close(code=1008,reason='Brain already attached');return
            self.connection=ws;self.stats['connections']+=1
            await ws.send(canonical({'type':'brain.ready','peer':self.peer}))
            sent=set()
            while True:
                for row in self._queued():
                    if row['id'] not in sent:
                        await ws.send(canonical({'type':'ghost.query','request_id':row['id'],'question':row['question'],
                                                 'deadline_ms':row['deadline']}))
                        sent.add(row['id'])
                try:
                    raw=await asyncio.wait_for(ws.recv(),.08)
                except TimeoutError:continue
                try:msg=json.loads(raw)
                except (ValueError,TypeError):msg=None
                result=self._accept(msg)
                self.stats['accepted' if result=='accepted' else 'rejected']+=1
                await ws.send(canonical({'type':'brain.receipt','status':result}))
        except (ConnectionClosed,TimeoutError,ValueError,TypeError):
            pass
        finally:
            if self.connection is ws:self.connection=None;self.stats['disconnects']+=1
    async def start(self,port=0):
        return await serve(self._peer,'127.0.0.1',port,origins=[None],max_size=16384,close_timeout=.5,ping_interval=15)
