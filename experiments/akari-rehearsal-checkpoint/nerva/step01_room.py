"""Step 0.1 on AKARI's regular room path. Unknown body evidence stays unknown."""
import hashlib
import json
import re
from .open_intent import OwnIntent
from .reciprocal_experience import ReciprocalExperience,state_vector
from .step01_agent import ExperienceActor
from .experiential_reasoning import infer

def encoding(intent):
    # Feature hashing of the Brain's own language and relations, never
    # a text-to-motor dictionary. It does not produce an action.
    words=re.findall(r"\w+",str(intent.method or "")+" "+str(intent.effect or {}))
    vals=[0.]*8
    for w in words:
        h=hashlib.sha256(w.casefold().encode()).digest()
        vals[h[0]%8]+=(1. if h[1]%2 else -1.)
    q=max(1,sum(abs(a) for a in vals))
    return [a/q for a in vals]

def visible_factors(seen):
    """Numerically sensed properties only; unknown visibility carries no value."""
    out={}
    for entry in seen.get("visible",[]):
        if entry.get("visibility")!="visible" or not entry.get("id"):continue
        k={}
        distance=entry.get("distance")
        bearing=entry.get("bearing_rad")
        if type(distance) in (int,float) and 0<=distance<=30.:
            k["distance"]=float(distance)/5.
        if type(bearing) in (int,float) and -3.2<=bearing<=3.2:
            k["angle_off_center"]=abs(float(bearing))/3.2
        if k:out[entry["id"]]=k
    return out

class RoomLearning:
    def __init__(self,db):
        self.reciprocity=ReciprocalExperience(db)
        self.actions=ExperienceActor(db)
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS step01_room_explanations(
                    id TEXT PRIMARY KEY,room TEXT NOT NULL,payload TEXT NOT NULL)""")
        self.pending=None
        self.prior_by_room={}

    def think(self,seen,heart,packet):
        room="regular:"+seen["place"]
        sensed=seen.get("scene_awareness") or {}
        feet=sensed.get("supported_feet")
        senses={"feet_on_floor":feet if isinstance(feet,list) else []}
        base=state_vector(senses,heart)
        nerve=self.reciprocity.predict("nerva",room,base)["prediction"]
        ghost=self.reciprocity.predict("ghost",room,state_vector(senses,heart,body=nerve))["prediction"]
        brain=self.reciprocity.predict("brain",room,state_vector(senses,heart,body=nerve,ghost=ghost))["prediction"]
        seen_ids={x["id"] for x in seen.get("visible",[]) if x.get("visibility")=="visible" and x.get("id")}
        matches=[]
        for raw, in self.db.execute("""SELECT payload FROM step01_room_explanations
                            WHERE room=? ORDER BY rowid DESC LIMIT 24""",(room,)):
            prior=json.loads(raw)
            # Do not reintroduce an earlier invisible object as a current fact.
            if prior["target"] in seen_ids or prior["target"]=="":
                matches.append(prior)
        if matches:
            comparison=[]
            for p in matches:
                factors=p.get("observed_conditions")
                if not factors:continue
                comparison.append({"context":room+":"+p["target"]+":"+str(p["method_tried"]),
                    "id":p["id"],"factors":factors,"source":"measured",
                    "result":{"task":float(p["observed_effect"]["state"]=="achieved")}})
            questions=[]
            for k in dict.fromkeys(x["context"] for x in comparison):
                questions.extend(infer(comparison,k))
            packet["experience_to_explain"]={"observed":matches[:3],
                "condition_hypotheses":questions[:4],
                "question":"What about the attempted method plausibly explains the different outcomes? "
                           "What new condition or method could distinguish your explanations, without mistaking a hypothesis for a fact?"}
        x=state_vector(senses,heart,body=nerve,ghost=ghost)
        choice=self.actions.ghost_attention(room,x,heart,explore=True) if ghost is not None else None
        if choice:
            focused,interested,cautious=choice["allocation"]
            # These are the priorities used to consider this scene, not new
            # facts, emotions to announce, or commands to actuators.
            packet["learned_attention_in_this_scene"]={"focus":focused,"interest":interested,"caution":cautious}
            packet["ghost_experience_hypotheses"]=choice["reasoning_from_experience"]["explanations"][:3]
            heart["attention"]=round(.75*heart["attention"]+.25*focused,3)
        if nerve is not None:
            packet["expected_body_consequences"]=nerve
        if brain is not None:
            packet["expected_trial_consequences"]=brain
        self.pending={"room":room,"state":x,"id":None,"action":None,"ghost":choice,
                      "observed_conditions":visible_factors(seen),
                      "views":{"brain":x,"ghost":state_vector(senses,heart,body=nerve),
                               "nerva":state_vector(senses,heart,body=nerve,ghost=ghost)}}
        return brain is not None

    def choose(self,uid,options):
        ctx=self.pending
        if not ctx:return options[0]
        own=[p for p in options if isinstance(p,OwnIntent) and p.valid and p.purpose
             and (p.method or p.effect) and not p.request and not p.hold]
        if not own:
            self.pending=None
            return options[0]
        features=[encoding(x) for x in own]
        next_choice=self.actions.choose(ctx["room"],"brain",ctx["state"],features)
        i=next_choice["index"]
        ctx.update(id=uid,action=features[i],method=own[i].method or own[i].effect,
                   purpose=own[i].purpose)
        return own[i]

    def learn(self,command,receipt,effect):
        ctx,self.pending=self.pending,None
        if (ctx is None or command["id"]!=ctx["id"] or command.get("choice_source")!="brain_ghost"
            or receipt["intervention"]!="none_reported" or not effect or
            effect.get("state") not in {"achieved","not_achieved"}):
            return False
        # A measured step can prove success or failure without proving
        # human-like movement or measuring its mechanical energy.
        result={"task":float(effect["state"]=="achieved"),"natural":None,"economy":None}
        room=ctx["room"]
        trace=command["id"]
        last=self.prior_by_room.get(room)
        self.reciprocity.fit(trace,room,ctx["views"],result)
        brain=self.actions.learn(trace,room,"brain",ctx["state"],ctx["action"],result,predecessor=last)
        if ctx["ghost"]:
            self.actions.learn(trace,room,"ghost",ctx["state"],ctx["ghost"]["action_features"],result,predecessor=last)
        self.prior_by_room[room]=trace
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO step01_room_explanations VALUES (?,?,?)",
                (trace,room,json.dumps({"target":command.get("object",""),"id":trace,
                  "intended_effect":ctx["purpose"],"method_tried":ctx["method"],
                  "observed_effect":effect,"observed_conditions":ctx["observed_conditions"].get(command.get("object")),
                  "natural":None,"effort":None},ensure_ascii=False,allow_nan=False)))
        return brain
