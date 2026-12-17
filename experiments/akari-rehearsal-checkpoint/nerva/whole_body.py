"""Incremental mapping from self-tried joint inputs to measured effects."""
import json
import math
import random
from .body_learning import numbers
from .kinetic_tutor import INDICES, installed_tutor
from .motor_reasoning import solve_from_experience

AXES=14
EFFECTS=15
CAP=.075

def stance_state(value):
    """Foot-to-pelvis geometry and floor contact, never inferred load."""
    if not numbers(value,10,2.) or any(value[i] not in (0.,1.) for i in (4,9)):
        return None
    if any(abs(value[i])>.45 for i in (3,8)):
        return None
    return [round(a,5) for a in value]

def stance_weight(a,b):
    # Match support continuity first, then continuous measured geometry.
    cost=sum(((a[i]-b[i])/.075)**2 for i in (0,1,2,5,6,7))
    cost+=sum(((a[i]-b[i])/.023)**2 for i in (3,8))
    cost+=2.4*sum(a[i]!=b[i] for i in (4,9))
    return math.exp(-.5*cost)

def support_receipt(start,end,drift):
    if start is None or end is None or not isinstance(drift,dict):
        return {}
    active=lambda state: {side for side,i in (("left",4),("right",9)) if state[i]==1.}
    a,b=active(start),active(end)
    kept=a&b
    fixed={k for k in kept if type(drift.get(k)) in (int,float) and 0.<=drift[k]<=.008}
    return dict(start_geometric_support=sorted(a),end_geometric_support=sorted(b),
        released_endpoints=sorted(a-b),new_endpoints=sorted(b-a),stationary_support=sorted(fixed),
        slide_or_unverified=bool(kept-fixed),
        support_change_candidate=bool(fixed and (a!=b)),load_transfer_confirmed=False)


class WholeBody:
    def __init__(self, db, rng=None):
        self.db=db
        self.rng=rng or random.SystemRandom()
        self.tutor=installed_tutor()
        self.latest_motor_explanation=None
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS whole_body_effects(
                id TEXT PRIMARY KEY, inputs TEXT NOT NULL, effect TEXT NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS whole_body_stance(
                id TEXT PRIMARY KEY, start TEXT NOT NULL, end TEXT NOT NULL)""")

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

    def _nearby(self, state):
        items=self.db.execute("""SELECT e.inputs,e.effect,s.start FROM whole_body_effects e
            LEFT JOIN whole_body_stance s ON e.id=s.id ORDER BY e.rowid DESC""").fetchall()
        if state is None:
            return [(json.loads(x),json.loads(y),1.) for x,y,z in items if z is None]
        return [(json.loads(x),json.loads(y),w) for x,y,z in items if z is not None
                and (w:=stance_weight(state,json.loads(z)))>=.06]

    def _mapping(self, data):
        if len(data)<8 or sum(w for _,_,w in data)<5.8:return None
        w=[[0.]*EFFECTS for _ in range(AXES)]
        for _ in range(36):
            for x,y,weight in reversed(data):
                active=[(i,a) for i,a in enumerate(x) if a]
                skip=.62*weight/(.002+sum(a*a for _,a in active))
                error=[o-sum(w[i][j]*a for i,a in active) for j,o in enumerate(y)]
                for i,a in active:
                    for j,e in enumerate(error):w[i][j]+=skip*a*e
        return w

    def prediction(self, command, state=None):
        if not numbers(command,AXES,CAP):return None
        w=self._mapping(self._nearby(stance_state(state)))
        return [round(sum(a*w[i][j] for i,a in enumerate(command)),5) for j in range(EFFECTS)] if w else None

    def plan(self,state=None,*,seeking_view=False):
        self.latest_motor_explanation=None
        state=stance_state(state)
        data=self._nearby(state)
        if len(data)<14 or self.rng.random()<.42:return self.explore(),None
        w=self._mapping(data)
        if not w:return self.explore(),None
        if seeking_view:
            # Search continuous input combinations, scored by this body's
            # learned horizontal pelvis response, not a trajectory or point
            # chosen by Kura. Weak prediction falls back to exploration.
            draws=[self.explore() for _ in range(16)]
            def estimate(x):
                return [sum(a*w[i][j] for i,a in enumerate(x)) for j in range(EFFECTS)]
            # Favor a measurable change of vantage; do not reward a big foot slide.
            cmd=max(draws,key=lambda x: (
                (lambda y:math.hypot(y[0],y[2])-.55*max(math.hypot(y[9],y[11]),
                                                        math.hypot(y[12],y[14])))(estimate(x))))
            aim=estimate(cmd)
            if math.hypot(aim[0],aim[2])>=.004:
                inferred=solve_from_experience(data,aim,CAP,seed=self.rng.randrange(2**24))
                if inferred:
                    self.latest_motor_explanation=inferred
                    return inferred["command"],aim
            return cmd,aim if math.hypot(aim[0],aim[2])>=.004 else None
        rows=sorted(data[:48],key=lambda row:-row[2])[:16]
        (_,x,_),(_,y,_)=self.rng.sample(rows,2)
        t=self.rng.uniform(.25,.75)
        goal=[round(t*a+(1.-t)*b,5) for a,b in zip(x,y)]
        inferred=solve_from_experience(data,goal,CAP,seed=self.rng.randrange(2**24))
        if inferred:
            self.latest_motor_explanation=inferred
            return inferred["command"],goal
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
        start_ctx=stance_state(physical.get('start_stance'))
        end_ctx=stance_state(physical.get('end_stance'))
        if (start_ctx is None)!=(end_ctx is None):
            return None
        predicted=self.prediction(command,start_ctx)
        support_change=support_receipt(start_ctx,end_ctx,physical.get("anchor_drift_per_foot_m"))
        pelvis=physical.get('root_delta_m')
        drift=physical.get('support_pivot_drift_m')
        pivots=physical.get('support_pivot_count')
        if not (numbers(pelvis,3,.06) and type(drift) in (float,int) and 0<=drift<=.034
                and type(pivots) is int and 1<=pivots<=2 and type(physical.get('persisted_position')) is bool):
            return None
        if physical['persisted_position']:
            start,end=physical.get('start_origin_m'),physical.get('end_origin_m')
            if (not numbers(start,3,100.) or not numbers(end,3,100.)
                    or math.dist([b-a for a,b in zip(start,end)],pelvis)>.0005):
                return None
        saved=False
        if train:
            with self.db:
                saved=self.db.execute("INSERT OR IGNORE INTO whole_body_effects VALUES (?,?,?)",
                    (token,json.dumps(command),json.dumps(actual))).rowcount==1
                if saved and start_ctx is not None:
                    self.db.execute("INSERT INTO whole_body_stance VALUES (?,?,?)",
                                    (token,json.dumps(start_ctx),json.dumps(end_ctx)))
                self.db.execute("""DELETE FROM whole_body_effects WHERE rowid IN
                    (SELECT rowid FROM whole_body_effects ORDER BY rowid DESC LIMIT -1 OFFSET 160)""")
                self.db.execute("DELETE FROM whole_body_stance WHERE id NOT IN (SELECT id FROM whole_body_effects)")
        anchor=dict(root_delta_m=pelvis,support_pivot_drift_m=drift,support_pivot_count=pivots,
                    persisted_position=physical['persisted_position'],**support_change)
        if start_ctx is not None:anchor["measured_stance_conditioning"]=True
        if physical['persisted_position']:
            anchor.update(start_origin_m=start,end_origin_m=end)
        reason=self.latest_motor_explanation
        if reason is not None and reason["command"]!=command:reason=None
        return {'intervened':False,'saved':saved,'inputs':command,'observed_m':actual,'support_geometry':anchor,
                'motor_hypothesis':reason,
                'prediction_m':predicted,'learned_samples':self.count()}

