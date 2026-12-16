"""Incremental mapping from self-tried joint inputs to measured effects."""
import json
import math
import random
from .body_learning import numbers
from .kinetic_tutor import INDICES, installed_tutor

AXES=14
EFFECTS=15
CAP=.075

class WholeBody:
    def __init__(self, db, rng=None):
        self.db=db
        self.rng=rng or random.SystemRandom()
        self.tutor=installed_tutor()
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS whole_body_effects(
                id TEXT PRIMARY KEY, inputs TEXT NOT NULL, effect TEXT NOT NULL)""")

    def count(self):
        return self.db.execute("SELECT COUNT(*) FROM whole_body_effects").fetchone()[0]

    def explore(self):
        # The lesson biases early leg coordination only. Upper-body exploration
        # and self-measured inverse control are unchanged; prior draws flatten
        # as this body accumulates its own observations.
        if self.tutor is not None and self.rng.random()<.72/(1.+self.count()/24.):
            result=[0.]*AXES
            for k,v in zip(INDICES,self.tutor.draw(self.rng)):
                result[k]=v
            upper=self.rng.randrange(8)
            result[upper]=round(self.rng.uniform(-CAP,CAP),4)
            return result
        # Sparse independent values keep early exploration bounded. No list
        # of moves, directions or anatomical sequences is sampled.
        result=[0.]*AXES
        for k in self.rng.sample(range(AXES),3):
            result[k]=round(self.rng.uniform(-CAP,CAP),4)
        return result

    def _mapping(self):
        rows=self.db.execute("SELECT inputs,effect FROM whole_body_effects ORDER BY rowid").fetchall()
        if len(rows)<8:return None
        w=[[0.]*EFFECTS for _ in range(AXES)]
        data=[(json.loads(x),json.loads(y)) for x,y in rows]
        for _ in range(36):
            for x,y in data:
                active=[(i,a) for i,a in enumerate(x) if a]
                skip=.62/(.002+sum(a*a for _,a in active))
                error=[o-sum(w[i][j]*a for i,a in active) for j,o in enumerate(y)]
                for i,a in active:
                    for j,e in enumerate(error):w[i][j]+=skip*a*e
        return w

    def prediction(self, command):
        if not numbers(command,AXES,CAP):return None
        w=self._mapping()
        return [round(sum(a*w[i][j] for i,a in enumerate(command)),5) for j in range(EFFECTS)] if w else None

    def plan(self):
        rows=self.db.execute("SELECT effect FROM whole_body_effects ORDER BY rowid DESC LIMIT 32").fetchall()
        if len(rows)<14 or self.rng.random()<.42:return self.explore(),None
        w=self._mapping()
        if not w:return self.explore(),None
        x,y=(json.loads(row[0]) for row in self.rng.sample(rows,2))
        t=self.rng.uniform(.25,.75)
        goal=[round(t*a+(1.-t)*b,5) for a,b in zip(x,y)]
        rate=.55/(.002+sum(v*v for row in w for v in row))
        cmd=[0.]*AXES
        for _ in range(65):
            err=[g-sum(cmd[i]*w[i][j] for i in range(AXES)) for j,g in enumerate(goal)]
            cmd=[max(-CAP,min(CAP,a+rate*(sum(b*e for b,e in zip(row,err))-.0006*a)))
                 for row,a in zip(w,cmd)]
        return ([round(x,4) for x in cmd],goal) if math.hypot(*cmd)>=.018 else (self.explore(),None)

    def observe(self,token,command,physical,train):
        if not numbers(command,AXES,CAP) or not isinstance(physical,dict):
            return None
        if physical.get('input_count')!=AXES:
            return None
        if physical.get('intervened') is True:
            return {'intervened':True,'saved':False}
        actual=physical.get('displacement_m')
        if (physical.get('intervened') is not False or not numbers(actual,EFFECTS,.18)
                or math.hypot(*command)<.014):
            return None
        predicted=self.prediction(command)
        pelvis=physical.get('root_delta_m')
        drift=physical.get('support_pivot_drift_m')
        pivots=physical.get('support_pivot_count')
        if not (numbers(pelvis,3,.06) and type(drift) in (float,int) and 0<=drift<=.034
                and type(pivots) is int and 1<=pivots<=2 and physical.get('persisted_position') is False):
            return None
        saved=False
        if train:
            with self.db:
                saved=self.db.execute("INSERT OR IGNORE INTO whole_body_effects VALUES (?,?,?)",
                    (token,json.dumps(command),json.dumps(actual))).rowcount==1
                self.db.execute("""DELETE FROM whole_body_effects WHERE rowid IN
                    (SELECT rowid FROM whole_body_effects ORDER BY rowid DESC LIMIT -1 OFFSET 160)""")
        anchor=dict(root_delta_m=pelvis,support_pivot_drift_m=drift,support_pivot_count=pivots,
                    persisted_position=False)
        return {'intervened':False,'saved':saved,'inputs':command,'observed_m':actual,'support_geometry':anchor,
                'prediction_m':predicted,'learned_samples':self.count()}

