"""Local trial learning for voluntary planar movement. No map search or prescribed routes."""
import math
import random

HEADINGS=(0.,-.55,.55,-1.05,1.05,-1.55,1.55,-2.05,2.05,math.pi)
def angle(x):
    return math.atan2(math.sin(x),math.cos(x))

class FreePractice:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS free_body_trial(
                id TEXT PRIMARY KEY, state TEXT NOT NULL, choice INTEGER NOT NULL,
                reward REAL NOT NULL, outcome TEXT NOT NULL, criticised INTEGER NOT NULL DEFAULT 0)""")
    def choose(self,seen,command):
        field=seen.get("free_body")
        if command.get("intent")!="approach" or not field:return None
        subject=next((x for x in seen["visible"] if x["id"]==command["object"]),None)
        if not subject:return None
        rel=subject.get("relative_m")
        if not rel:return None
        bearing=angle(math.atan2(rel[0],rel[2])-field["heading"])
        # Remember relationships of nearby shapes to the goal, not scene names or object IDs.
        nearby=[]
        for x in seen["visible"]:
            if x.get("kind")!="obstacle" or not x.get("relative_m"):continue
            rx,_,rz=x["relative_m"]
            d=math.hypot(rx,rz)
            if d<1.0:
                a=angle(math.atan2(rx,rz)-field["heading"]-bearing)
                nearby.append((round(a/.52),round(d/.32)))
        state=repr(sorted(nearby))
        rows=self.db.execute("""SELECT choice,avg(reward),count(*) FROM free_body_trial
            WHERE state=? GROUP BY choice""",(state,)).fetchall()
        history={i:(r,n) for i,r,n in rows}
        def score(i):
            # Prefer useful travel, but an untried direction can beat a failing one.
            r,n=history.get(i,(0.,0))
            return .27*math.cos(HEADINGS[i])+r+.16/math.sqrt(n+1)
        # Random only on a true tie so the lab doesn't always hand AKARI the same side.
        scores=[score(i) for i in range(len(HEADINGS))]
        options=[i for i,v in enumerate(scores) if abs(v-max(scores))<1e-8]
        i=random.choice(options)
        return {"state":state,"choice":i,"turn":round(max(-1.57,min(1.57,angle(bearing+HEADINGS[i]))),4),
                "length":round(min(.34,max(.08,math.hypot(rel[0],rel[2])-.62)),4)}
    def remember(self,uid,plan,body):
        status=body.get("result")
        if status not in ("stepped","arrived","blocked"):return False
        progress=body.get("progress")
        if type(progress) not in (int,float) or not math.isfinite(progress) or abs(progress)>.7:return False
        reward= -1.0 if status=="blocked" else max(-.45,min(.55,progress*1.4))
        if status=="arrived":reward+=.36
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO free_body_trial VALUES (?,?,?,?,?,0)",
                            (uid,plan["state"],plan["choice"],reward,status))
            self.db.execute("""DELETE FROM free_body_trial WHERE id IN (
                SELECT id FROM free_body_trial ORDER BY rowid DESC LIMIT -1 OFFSET 512)""")
        return True
    def critique(self,uid):
        # One non-directional judgement on the latest take; no substitute action.
        with self.db:
            return bool(self.db.execute("""UPDATE free_body_trial SET reward=reward-.65,criticised=1
                     WHERE id=? AND criticised=0""",(uid,)).rowcount)



class FreeCadence:
    """Schedule room changes, not actions. Rest never masquerades as training progress."""
    def __init__(self):
        self.scene_steps=0
        self.waits=0

    def observe(self,intent,outcome):
        if intent in ('sleep','drowsy'):
            self.waits=0
            return {'change':False,'label':'休息中（身体の学習なし）','rest_ms':9000}
        self.scene_steps+=1
        waiting=intent=='wait' and outcome=='idle'
        self.waits=self.waits+1 if waiting else 0
        change=self.waits>=4 or self.scene_steps>=12
        if change:
            self.scene_steps=0
            self.waits=0
        return {'change':change,'label':'様子見（身体の学習なし）' if waiting else '観察・身体の実測更新なし',
                'rest_ms':0}
