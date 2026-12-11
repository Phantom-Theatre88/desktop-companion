"""Local AKARI Ghost Learning A integration, not a new personality LOCK."""
from __future__ import annotations
from contextlib import closing
from dataclasses import asdict
import json, sqlite3, math
from pathlib import Path
from ghost_core import Ghost, SemanticEvent, HeartSnapshot, Experience, Behavior, Relationship
from ghost_auto import GhostAutonomy

RULE='memory-a-lab-v1'
# Test configuration only, not a formal personality coefficient or retention policy.
HALF_LIFE_DAYS=30
MIN_EVIDENCE=3
MSEC_DAY=86400000
DDL="""
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS trends (
 actor TEXT NOT NULL, kind TEXT NOT NULL, situation TEXT NOT NULL,
 count INTEGER NOT NULL, positive REAL NOT NULL, adverse REAL NOT NULL,
 last_ms INTEGER NOT NULL, effective_count REAL NOT NULL, PRIMARY KEY(actor,kind,situation)
);
CREATE TABLE IF NOT EXISTS episodes (
 event_id TEXT PRIMARY KEY, actor_id TEXT, kind TEXT NOT NULL, situation TEXT NOT NULL,
 occurred_ms INTEGER NOT NULL, facts TEXT NOT NULL, heart_before TEXT NOT NULL,
 heart_after TEXT NOT NULL, outcome TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS interpretations (
 id INTEGER PRIMARY KEY, event_id TEXT NOT NULL REFERENCES episodes(event_id),
 at_ms INTEGER NOT NULL, text TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS accepted (
 event_id TEXT PRIMARY KEY, at_ms INTEGER NOT NULL
);
"""
def factor(age_ms:int)->float:
    return 2.0**(-max(age_ms,0)/(HALF_LIFE_DAYS*MSEC_DAY))

class SQLiteMemory:
    """Memory is sole owner of events; ordinary repetitions are not episode rows."""
    def __init__(self, path:Path):
        path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.db=sqlite3.connect(path)
        self.db.row_factory=sqlite3.Row
        self.db.executescript(DDL)
        cols={r['name'] for r in self.db.execute('PRAGMA table_info(trends)')}
        if 'effective_count' not in cols:
            with self.db:
                self.db.execute('ALTER TABLE trends ADD COLUMN effective_count REAL NOT NULL DEFAULT 0')
                self.db.execute('UPDATE trends SET effective_count=count')
    def close(self):self.db.close()
    def _episode(self,row):
        view=self.db.execute(
            'SELECT text FROM interpretations WHERE event_id=? ORDER BY id DESC LIMIT 1',(row['event_id'],)).fetchone()
        return Experience(SemanticEvent(row['event_id'],row['kind'],row['occurred_ms'],row['actor_id']),
                          HeartSnapshot(**json.loads(row['heart_before'])),HeartSnapshot(**json.loads(row['heart_after'])),
                          view[0] if view else None)
    def recall(self,*,actor_id=None,kind=None):
        sql='SELECT * FROM episodes WHERE 1=1'
        bindings=[]
        if actor_id is not None:sql+=' AND actor_id=?';bindings.append(actor_id)
        if kind is not None:sql+=' AND kind=?';bindings.append(kind)
        return tuple(self._episode(r) for r in self.db.execute(sql+' ORDER BY occurred_ms,event_id',bindings))
    def trend(self,actor,kind,situation,at_ms):
        row=self.db.execute('SELECT * FROM trends WHERE actor=? AND kind=? AND situation=?',
                            (actor or '',kind,situation)).fetchone()
        if not row or row['last_ms']>at_ms:return None
        d=dict(row)
        k=factor(at_ms-d['last_ms'])
        d['positive']*=k;d['adverse']*=k;d['effective_count']*=k
        return d
    def commit(self,exp:Experience,*,situation='ambient',outcome='unknown',important=False,facts='',initial_guess=None):
        e=exp.event
        if not e.event_id or outcome not in {'positive','adverse','neutral','unknown'} or e.occurred_ms<0:
            raise ValueError('invalid experience')
        if initial_guess is not None and not important:raise ValueError('preserve an interpreted event as an episode')
        with self.db:
            latest=self.db.execute('SELECT max(at_ms) FROM accepted').fetchone()[0]
            if latest is not None and e.occurred_ms<latest:raise ValueError('events must be committed in time order')
            self.db.execute('INSERT INTO accepted VALUES (?,?)',(e.event_id,e.occurred_ms))
            last=self.trend(e.actor_id,e.kind,situation,e.occurred_ms)
            prior=(last['count'],last['positive'],last['adverse'],last['effective_count']) if last else (0,0.,0.,0.)
            self.db.execute('INSERT OR REPLACE INTO trends(actor,kind,situation,count,positive,adverse,last_ms,effective_count) VALUES (?,?,?,?,?,?,?,?)',
                            (e.actor_id or '',e.kind,situation,prior[0]+1,prior[1]+(outcome=='positive'),
                             prior[2]+(outcome=='adverse'),e.occurred_ms,prior[3]+1.0))
            if important:
                self.db.execute('INSERT INTO episodes VALUES (?,?,?,?,?,?,?,?,?)',
                                (e.event_id,e.actor_id,e.kind,situation,e.occurred_ms,facts,
                                 json.dumps(asdict(exp.heart_before)),json.dumps(asdict(exp.heart_after)),outcome))
                if initial_guess:
                    self.db.execute('INSERT INTO interpretations(event_id,at_ms,text) VALUES (?,?,?)',
                                    (e.event_id,e.occurred_ms,initial_guess))
            # Dedup bookkeeping is bounded; older, out-of-order incoming events are rejected.
            self.db.execute('DELETE FROM accepted WHERE rowid IN (SELECT rowid FROM accepted ORDER BY rowid DESC LIMIT -1 OFFSET 128)')
    def reinterpret(self,event_id,interpretation,at_ms=None):
        row=self.db.execute('SELECT occurred_ms FROM episodes WHERE event_id=?',(event_id,)).fetchone()
        if not row:raise KeyError(event_id)
        with self.db:
            last=self.db.execute('SELECT max(at_ms) FROM interpretations WHERE event_id=?',(event_id,)).fetchone()[0]
            stamp=at_ms if at_ms is not None else max(row[0],last or row[0])+1
            if stamp<max(row[0],last or row[0]):raise ValueError('interpretation predates memory')
            self.db.execute('INSERT INTO interpretations(event_id,at_ms,text) VALUES (?,?,?)',(event_id,stamp,interpretation))
    def counts(self):
        return {name:self.db.execute(f'SELECT count(*) FROM {name}').fetchone()[0]
                for name in ('trends','episodes','interpretations','accepted')}

class EvidenceRelationship(Relationship):
    def support(self,event,situation):
        if not event.actor_id:return None  # No guessing an identity.
        return self._memory.trend(event.actor_id,event.kind,situation,event.occurred_ms)

class EvidenceBehavior(Behavior):
    """First meaningful branch only: semantic assessment, never bone angles."""
    def choose(self,snapshot,baseline,support,*,override,own_outcome=None):
        base={'intent':baseline,'reason':'existing_heart_time','evidence':support,'rule':RULE}
        if override or baseline in {'sleep','drowsy'} or not support:return base
        pos,neg=support['positive'],support['adverse']
        if pos+neg<MIN_EVIDENCE or abs(pos-neg)<1:return base
        # A test policy for the path, not approved long-term personality tuning.
        if pos>neg and own_outcome:
            # Limited development rule: when the last situational attempt could not
            # finish, favor gathering evidence before another approach. Never score the visitor.
            if own_outcome['adverse']>own_outcome['positive']+.5:
                return {**base,'intent':'observe_before_engaging','reason':'prior_own_action_did_not_complete',
                        'own_outcome':own_outcome}
        return {**base,'intent':'attend' if pos>neg else 'observe_before_engaging',
                'reason':'remembered_relationship_experience'}

class PersistentGhost(Ghost):
    def __init__(self,path,initial=None):
        super().__init__(initial or HeartSnapshot(.60,.50,0))
        self.memory=SQLiteMemory(path)
        self.relationship=EvidenceRelationship(self.memory)
        self.behavior=EvidenceBehavior()
        self.runtime=GhostAutonomy()
        self._epoch_ms=None
    def record(self,event,after,**metadata):
        self.time.tick(event.occurred_ms)
        context=self.experience_context(event)
        exp=Experience(event,context.heart_before,after)
        self.memory.commit(exp,**metadata)
        self.heart.observe(after)
        return context,exp
    def record_outcome(self,event_id,at_ms,situation,intent,observed):
        if intent not in {'attend','observe_before_engaging'}:
            return False
        if observed.get('id')!=event_id or observed.get('intent_received')!=intent:
            return False  # The body result must belong to THIS choice/take.
        if self.memory.db.execute(
            'SELECT 1 FROM accepted WHERE event_id=? UNION ALL SELECT 1 FROM episodes WHERE event_id=?',
            (event_id+'-completion',event_id+'-completion')).fetchone():
            return False
        amount=observed.get('head_peak_rad')
        if type(amount) not in (int,float) or not math.isfinite(amount) or not 0<=amount<=math.pi:
            return False
        if not observed.get('rig_bound') or not observed.get('constraints_ok'):
            return False  # untrusted feedback is not an experience
        visible=observed.get('visitor_remained_visible')
        if not isinstance(visible,bool):
            return False
        kind='own_action_result:'+intent
        data={'visitor_remained_visible':visible,'measured_head_peak_rad':observed.get('head_peak_rad')}
        event=SemanticEvent(event_id+'-completion',kind,at_ms,None)
        self.record(event,self.heart.snapshot(),situation=situation,
                    outcome='positive' if visible else 'adverse',
                    important=not visible,facts=json.dumps(data,ensure_ascii=False))
        return True
    def choose(self,event,situation,*,override=False):
        if self._epoch_ms is None:self._epoch_ms=event.occurred_ms-self.runtime.elapsed_ms
        self.runtime.tick(event.occurred_ms-self._epoch_ms)
        support=self.relationship.support(event,situation)
        actions=self.memory.trend(None,'own_action_result:attend',situation,event.occurred_ms)
        result=self.behavior.choose(self.heart.snapshot(),self.runtime.action,support,override=override,own_outcome=actions)
        return {**result,'event_id':event.event_id,'heart':asdict(self.heart.snapshot())}

def compress_proof(path:Path):
    with closing(PersistentGhost(path).memory) as m:
        return m.counts()
