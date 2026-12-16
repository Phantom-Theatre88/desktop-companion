"""AKARI Step 0.1: three separate learned views of the same experience.

This file neither generates joint commands nor judges whether an unreviewed
motion is natural. It learns conditional consequences for the three roles.
"""
import hashlib
import json
import math
import numpy as np

ROLES=("brain","ghost","nerva")
SIGNALS=("task","natural","economy")
SIZE=16

def _unit(n):
    if type(n) not in (int,float) or not math.isfinite(n):
        return 0.
    return min(1.,max(0.,float(n)))

def _prob(v):
    return 1/(1+np.exp(-np.clip(v,-30,30)))

def _context(features):
    a=np.asarray(features,dtype=float)
    if a.shape!=(SIZE,) or not np.isfinite(a).all():
        raise ValueError("invalid common observation")
    return a

class ReciprocalExperience:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS akari_step01_events(
                id TEXT NOT NULL, namespace TEXT NOT NULL, learned INTEGER NOT NULL,
                packet TEXT NOT NULL, PRIMARY KEY(id,namespace))""")
            db.execute("""CREATE TABLE IF NOT EXISTS akari_step01_network(
                role TEXT NOT NULL, namespace TEXT NOT NULL, samples INTEGER NOT NULL,
                weights TEXT NOT NULL, PRIMARY KEY(role,namespace))""")

    def _load(self,role,namespace):
        con=self.db.execute("SELECT samples,weights FROM akari_step01_network WHERE role=? AND namespace=?",
                            (role,namespace)).fetchone()
        if con:
            d=json.loads(con[1])
            if isinstance(d,list):return con[0],[np.asarray(a,dtype=float) for a in d],[0,0,0]
            return con[0],[np.asarray(a,dtype=float) for a in d["matrix"]],d["known"]
        seed=int.from_bytes(hashlib.sha256(role.encode()).digest()[:4],"big")
        rng=np.random.default_rng(seed)
        return 0,[rng.normal(0,.18,(SIZE,24)),np.zeros(24),rng.normal(0,.13,(24,3)),np.zeros(3)],[0,0,0]

    def predict(self,role,namespace,features):
        n,(a,b,c,d),known=self._load(role,namespace)
        v=_prob(np.tanh(_context(features)@a+b)@c+d)
        return {"samples":n,"prediction":{k:(float(x) if count else None) for k,x,count in zip(SIGNALS,v,known)} if n else None}

    def fit(self,trace,namespace,before,outcome):
        """Update only known consequences. Successful and failed events both teach."""
        if set(before)!=set(ROLES):raise ValueError("all three roles must precede the same outcome")
        if set(outcome)!=set(SIGNALS):raise ValueError("unrecognized outcome shape")
        if not isinstance(trace,str) or not trace or len(trace)>100:raise ValueError("missing local trace")
        for val in outcome.values():
            if val is not None and (type(val) not in (int,float) or not math.isfinite(val) or not 0<=val<=1):
                raise ValueError("outcome outside validated scale")
        vecs={k:_context(v) for k,v in before.items()}
        y=np.array([outcome[k] if outcome[k] is not None else .0 for k in SIGNALS])
        mask=np.array([outcome[k] is not None for k in SIGNALS])
        if outcome["task"] is None:return {}
        with self.db:
            cur=self.db.execute("INSERT OR IGNORE INTO akari_step01_events VALUES (?,?,1,?)",
                 (trace,namespace,json.dumps({"observations":{k:v.tolist() for k,v in vecs.items()},
                                             "outcome":outcome},allow_nan=False)))
            if not cur.rowcount:return {}
            learned={}
            for role,x in vecs.items():
                n,w,known=self._load(role,namespace)
                a,b,c,d=w
                h=np.tanh(x@a+b)
                p=_prob(h@c+d)
                err=(p-y)*mask
                z=(c@err)*(1-h*h)
                lr=.065/(1+.018*n)
                a-=lr*np.outer(x,z);b-=lr*z;c-=lr*np.outer(h,err);d-=lr*err
                self.db.execute("""INSERT OR REPLACE INTO akari_step01_network VALUES (?,?,?,?)""",
                   (role,namespace,n+1,json.dumps({"matrix":[v.tolist() for v in w],
                                           "known":[k+int(m) for k,m in zip(known,mask)]},allow_nan=False)))
                learned[role]={"prior":{k:(float(x) if seen else None) for k,x,seen in zip(SIGNALS,p,known)} if n else None,
                               "updated":self.predict(role,namespace,x)}
        return learned

def state_vector(senses,heart,*,goal=None,body=None,ghost=None):
    """Fixed meanings, not a fixed set of permissible movements."""
    rays=senses.get("forward_distance_samples_m") or []
    feet=senses.get("feet_on_floor") or []
    body=body or {}; ghost=ghost or {}
    return [
        _unit(min(rays)/3.) if rays else 0., float(bool(rays)),
        _unit(sum(map(bool,feet))/2.) if feet else 0.,
        _unit(heart.get("mood")),_unit(heart.get("curiosity")),_unit(heart.get("comfort")),
        _unit(heart.get("attention")), _unit(heart.get("sleepiness")),
        _unit(goal), float(goal is not None),
        _unit(body.get("task")),_unit(body.get("natural")),float(body.get("natural") is not None),
        _unit(body.get("economy")),float(body.get("economy") is not None),
        _unit(ghost.get("natural"))
    ]

def returned(body_result):
    if body_result.get("policy_trial_schema")!=1 or body_result.get("viewer_closed"):
        return None
    body=body_result.get("candidate_after") or body_result.get("after")
    if not body or type(body.get("goal_met")) is not bool:return None
    n=body.get("naturalness_mean")
    # Unknown naturalness stays unknown. Mechanical economy is not a success
    # if a physically correct and human-like outcome was not actually observed.
    e=body.get("efficiency_mean") if n is not None and n>=.70 and body["goal_met"] else None
    return {"task":float(body["goal_met"]),"natural":n,"economy":e}
