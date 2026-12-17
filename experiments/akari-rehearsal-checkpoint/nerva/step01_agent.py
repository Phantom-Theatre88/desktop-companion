"""Experience-driven selection, not a bank of motions or correct answers.

Brain candidates come from the Brain. Ghost explores attention distributions.
NERVA's actual joint actions and costs remain learned by the continuous PPO
policy in the body runtime. The shared state is contextual, not a script.
"""
import hashlib
import json
import math
import secrets
import numpy as np
from .experiential_reasoning import infer,counterfactual_options

OUTCOMES=("task","natural","economy")
ACTORS=("brain","ghost")
WIDTH=24

def _number(n):
    return 0. if type(n) not in (float,int) or not math.isfinite(n) else float(np.clip(n,0.,1.))

def _encode(scene,candidate):
    a=np.asarray(scene,dtype=float)
    b=np.asarray(candidate,dtype=float)
    if a.shape!=(16,) or b.shape!=(8,) or not np.isfinite(a).all() or not np.isfinite(b).all():
        raise ValueError("invalid contextual option")
    return np.concatenate((a,b))

def _sigmoid(z):
    return 1./(1.+np.exp(-np.clip(z,-30.,30.)))

def brain_action(proposal):
    """Describe a Brain-authored option; this function invents no movements."""
    return [_number(proposal.get("velocity_x")),float(proposal.get("velocity_x") is not None),
            *[float(proposal.get("metric")==k) for k in ("terminated_early_fraction","median_slip_m","median_sim_time_s","median_velocity_m_s")],
            _number(proposal.get("information")),float(bool(proposal.get("why")))]

class ExperienceActor:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS akari_step01_actor_replay(
                id TEXT, body TEXT, actor TEXT, x TEXT, y TEXT,
                PRIMARY KEY(id,body,actor))""")
            db.execute("""CREATE TABLE IF NOT EXISTS akari_step01_actor_transition(
                id TEXT, body TEXT, actor TEXT, followup TEXT NOT NULL, PRIMARY KEY(id,body,actor))""")
            db.execute("""CREATE TABLE IF NOT EXISTS akari_step01_actor_weights(
                body TEXT, actor TEXT, w TEXT, observed TEXT, PRIMARY KEY(body,actor))""")

    def _state(self,body,actor):
        if actor not in ACTORS:raise ValueError("invalid role")
        row=self.db.execute("SELECT w,observed FROM akari_step01_actor_weights WHERE body=? AND actor=?",
                            (body,actor)).fetchone()
        if row:return [np.array(v,dtype=float) for v in json.loads(row[0])],json.loads(row[1])
        k=int.from_bytes(hashlib.sha256((actor+"-step01").encode()).digest()[:4],"big")
        rng=np.random.default_rng(k)
        return [rng.normal(0,.16,(WIDTH,32)),np.zeros(32),rng.normal(0,.12,(32,3)),np.zeros(3)],[0,0,0]

    def predict(self,body,actor,scene,action):
        w,seen=self._state(body,actor)
        x=_encode(scene,action)
        a,b,c,d=w
        p=_sigmoid(np.tanh(x@a+b)@c+d)
        return {k:float(v) if n else None for k,v,n in zip(OUTCOMES,p,seen)}

    def learn(self,id,body,actor,scene,action,result,*,predecessor=None):
        """Update nonlinear action values from actual matched consequences.

        The small replay model learns trial-level outcomes for Brain/Ghost. It
        is not an imitation of the LLM or the motor controller. Unknown targets
        are masked; an unsuccessful or inappropriate action is not 'efficient'.
        """
        if result is None or result.get("task") is None:return False
        x=_encode(scene,action)
        yy=[result.get(k) for k in OUTCOMES]
        if not all(v is None or (type(v) in (int,float) and math.isfinite(v) and 0<=v<=1) for v in yy):
            raise ValueError("unverified outcome")
        if yy[0]<.75 or yy[1] is None or yy[1]<.70:yy[2]=None
        with self.db:
            new=self.db.execute("INSERT OR IGNORE INTO akari_step01_actor_replay VALUES (?,?,?,?,?)",
                      (id,body,actor,json.dumps(x.tolist()),json.dumps(yy)))
            if not new.rowcount:return False
            w,count=self._state(body,actor)
            if predecessor is not None and predecessor!=id and self.db.execute(
                "SELECT 1 FROM akari_step01_actor_replay WHERE id=? AND body=? AND actor=?",
                (predecessor,body,actor)).fetchone():
                self.db.execute("INSERT OR IGNORE INTO akari_step01_actor_transition VALUES (?,?,?,?)",
                                (predecessor,body,actor,json.dumps(x.tolist())))
            data=self.db.execute("""SELECT r.x,r.y,t.followup FROM akari_step01_actor_replay AS r
                   LEFT JOIN akari_step01_actor_transition AS t
                   ON r.id=t.id AND r.body=t.body AND r.actor=t.actor
                   WHERE r.body=? AND r.actor=? ORDER BY r.rowid DESC LIMIT 128""",(body,actor)).fetchall()
            a,b,c,d=w
            X=np.array([json.loads(r[0]) for r in data])
            Y=[json.loads(r[1]) for r in data]
            mask=np.array([[v is not None for v in row] for row in Y])
            labels=np.array([[v if v is not None else 0. for v in row] for row in Y])
            # Freeze bootstrap estimates during the batch. This is a small
            # action-conditioned TD learner with replay, not a discrete motor
            # DQN nor an exact reproduction of a published architecture.
            for i,(_,_,future) in enumerate(data):
                if future is None:continue
                next_x=np.array(json.loads(future))
                prior=_sigmoid(np.tanh(next_x@a+b)@c+d)
                if mask[i,0] and count[0]>=3:
                    labels[i,0]=.78*labels[i,0]+.22*prior[0]
                # Never let future success waive a currently unnatural action.
            for _ in range(7):
                H=np.tanh(X@a+b)
                P=_sigmoid(H@c+d)
                err=(P-labels)*mask/max(1,len(X))
                z=(err@c.T)*(1-H*H)
                # Prior samples are revisited instead of learning only from the last event.
                a-=.085*(X.T@z); b-=.085*z.sum(axis=0)
                c-=.085*(H.T@err); d-=.085*err.sum(axis=0)
            count=[n+(v is not None) for n,v in zip(count,yy)]
            self.db.execute("INSERT OR REPLACE INTO akari_step01_actor_weights VALUES (?,?,?,?)",
               (body,actor,json.dumps([m.tolist() for m in w],allow_nan=False),json.dumps(count)))
        return True

    def choose(self,body,actor,scene,options,*,explore=False):
        """Choose among self-generated alternatives, never rename a bad action success.

        When there is no evidence, exploration is uncertainty, not a prediction
        of naturalness. Once estimates support likely appropriateness and task
        success, economy can influence the comparison.
        """
        if not options:return None
        vals=[self.predict(body,actor,scene,x) for x in options]
        def utility(q):
            task,natural,economy=(q[k] for k in OUTCOMES)
            return ((task if task is not None else .5)*.45+
                    (natural if natural is not None else .5)*.55+
                    (.15*economy if economy is not None and task is not None and task>=.75 and
                     natural is not None and natural>=.70 else 0.))
        scores=[utility(q) for q in vals]
        if explore:
            _,seen=self._state(body,actor)
            # Draw occasionally from a learned distribution instead of a fixed
            # route/gesture enumeration. Unknown values confer no efficiency.
            rng=np.random.default_rng(secrets.randbits(64))
            z=np.asarray(scores)*min(12.,2.+.35*min(seen[0],30))
            p=np.exp(z-z.max()); i=int(rng.choice(len(options),p=p/p.sum()))
        else:i=max(range(len(options)),key=lambda i:scores[i])
        return {"index":i,"predicted":vals[i],"why":"learned context-action values"}

    def explain_and_invent(self,body,actor,scene,current):
        rows=self.db.execute("""SELECT id,x,y FROM akari_step01_actor_replay
                     WHERE body=? AND actor=? ORDER BY rowid DESC LIMIT 40""",(body,actor))
        keys=list(current); cases=[]
        now=np.asarray(scene,dtype=float)
        for uid,x,y in rows:
            v=np.asarray(json.loads(x),dtype=float)
            if np.linalg.norm((v[:16]-now)[[0,2,3,4,5,7]])>.35:continue
            if actor=="brain" and v[17]!=1.:continue
            cases.append({"id":uid,"context":body,"source":"measured",
                          "factors":{k:float(z) for k,z in zip(keys,v[16:])},
                          "result":dict(zip(OUTCOMES,json.loads(y)))})
        bounds={k:(0.,.85 if k=="proposed_pace" else 1.) for k in current}
        return {"explanations":infer(cases,body),
                "untried_tests":counterfactual_options(current,bounds,cases,body)}

    def ghost_attention(self,body,scene,heart,*,explore):
        """Generate mixes of attention, not movement or externally fixed takes."""
        attention=_number(heart.get("attention"))
        curiosity=_number(heart.get("curiosity"))
        comfort=_number(heart.get("comfort"))
        base=np.array([attention,curiosity,1.-comfort])
        rng=np.random.default_rng(secrets.randbits(64))
        keys=("focus","interest","caution")
        active=self.explain_and_invent(body,"ghost",scene,dict(zip(keys,map(float,base))))
        generated=[np.array([p["test"][k] for k in keys]) for p in active["untried_tests"]]
        generated.extend(np.clip(base+rng.normal(0,.12,3),0.,1.) for _ in range(4))
        options=[[*map(float,a),0.,0.,0.,0.,0.] for a in generated]
        selected=self.choose(body,"ghost",scene,options,explore=explore)
        choice=options[selected["index"]]
        return {"allocation":choice[:3],"action_features":choice,"prediction":selected["predicted"],"reasoning_from_experience":active}
