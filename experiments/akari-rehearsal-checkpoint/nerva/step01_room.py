"""Step 0.1 on AKARI's regular room path. Unknown body evidence stays unknown."""
import hashlib
import re
from .open_intent import OwnIntent
from .reciprocal_experience import ReciprocalExperience,state_vector
from .step01_agent import ExperienceActor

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

class RoomLearning:
    def __init__(self,db):
        self.reciprocity=ReciprocalExperience(db)
        self.actions=ExperienceActor(db)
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
        x=state_vector(senses,heart,body=nerve,ghost=ghost)
        choice=self.actions.ghost_attention(room,x,heart,explore=True) if ghost is not None else None
        if choice:
            focused,interested,cautious=choice["allocation"]
            # These are the priorities used to consider this scene, not new
            # facts, emotions to announce, or commands to actuators.
            packet["learned_attention_in_this_scene"]={"focus":focused,"interest":interested,"caution":cautious}
            heart["attention"]=round(.75*heart["attention"]+.25*focused,3)
        if nerve is not None:
            packet["expected_body_consequences"]=nerve
        if brain is not None:
            packet["expected_trial_consequences"]=brain
        self.pending={"room":room,"state":x,"id":None,"action":None,"ghost":choice,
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
        ctx.update(id=uid,action=features[i])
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
        return brain
