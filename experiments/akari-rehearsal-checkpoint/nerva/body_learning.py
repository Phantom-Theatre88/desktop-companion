"""Learn how a narrow set of virtual joints affects proprioception.

Training data is only Character's observed rotations and hand displacement.
No trajectories, targets, movement vocabulary or desired answers live here.
"""
import json
import math
import random

RANGE=.13

def numbers(value,n,limit):
    return (isinstance(value,list) and len(value)==n and
            all(type(x) in (int,float) and math.isfinite(x) and abs(x)<=limit for x in value))

class BodyLearning:
    def __init__(self,db,rng=None):
        self.db=db
        self.rng=rng or random.SystemRandom()
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS proprioception_v1(
                id TEXT PRIMARY KEY, angles TEXT NOT NULL, shift TEXT NOT NULL)""")

    def explore(self):
        # Independent bounded stimuli, not a pose sequence.
        return [round(self.rng.uniform(-RANGE,RANGE),4) for _ in range(2)]

    @staticmethod
    def observed(packet, expected):
        if (not isinstance(packet,dict) or packet.get('intervened') is not False
                or not numbers(expected,2,RANGE) or not numbers(packet.get('angles_rad'),2,RANGE+.012)
                or not numbers(packet.get('hand_shift_m'),3,.12)):
            return None
        angles=packet['angles_rad']
        if max(abs(a-b) for a,b in zip(angles,expected))>.018 or math.hypot(*angles)<.016:
            return None
        return angles,packet['hand_shift_m']

    def remember(self,identity,packet,expected):
        sample=self.observed(packet,expected)
        if sample is None:
            return False
        with self.db:
            inserted=self.db.execute("INSERT OR IGNORE INTO proprioception_v1 VALUES (?,?,?)",
                        (identity,*(json.dumps(value) for value in sample))).rowcount
            self.db.execute("""DELETE FROM proprioception_v1 WHERE rowid IN
                (SELECT rowid FROM proprioception_v1 ORDER BY rowid DESC LIMIT -1 OFFSET 128)""")
        return inserted==1

    def samples(self):
        return self.db.execute("SELECT COUNT(*) FROM proprioception_v1").fetchone()[0]

    def _response_map(self):
        aa=bb=.0001
        ab=0.
        x=[0.,0.,0.]
        y=[0.,0.,0.]
        rows=self.db.execute("SELECT angles,shift FROM proprioception_v1").fetchall()
        if len(rows)<4:return None
        for raw,shift in rows:
            a,b=json.loads(raw)
            aa+=a*a;bb+=b*b;ab+=a*b
            for i,d in enumerate(json.loads(shift)):
                x[i]+=a*d;y[i]+=b*d
        determinant=aa*bb-ab*ab
        if determinant<.00006:return None
        return [((bb*u-ab*v)/determinant,(aa*v-ab*u)/determinant) for u,v in zip(x,y)]

    def predict(self,angles):
        if not numbers(angles,2,RANGE):return None
        template=self._response_map()
        if template is None:return None
        a,b=angles
        return [round(a*x+b*y,5) for x,y in template]

    def choose_input(self,goal):
        # Invert the learned sensitivity, not an authored mapping from
        # objectives to joint values. Bounds are safety limits, not examples.
        response=self._response_map()
        if response is None or not numbers(goal,3,.12):return None
        aa=sum(a*a for a,b in response)+.0001
        bb=sum(b*b for a,b in response)+.0001
        ab=sum(a*b for a,b in response)
        x=sum(a*d for (a,b),d in zip(response,goal))
        y=sum(b*d for (a,b),d in zip(response,goal))
        det=aa*bb-ab*ab
        return [round(max(-RANGE,min(RANGE,value/det)),4) for value in (bb*x-ab*y,aa*y-ab*x)]

    def plan(self):
        if self.samples()>=8 and self.rng.random()<.6:
            results=self.db.execute("SELECT shift FROM proprioception_v1 ORDER BY rowid DESC LIMIT 20").fetchall()
            one,two=(json.loads(row[0]) for row in self.rng.sample(results,2))
            mix=self.rng.uniform(.23,.77)
            goal=[round(mix*a+(1.-mix)*b,5) for a,b in zip(one,two)]
            trial=self.choose_input(goal)
            if trial and math.hypot(*trial)>=.018:
                return trial,goal
        return self.explore(),None

