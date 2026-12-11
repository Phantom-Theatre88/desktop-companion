"""Stage input for local rehearsal. Facts, Heart and instructions stay separate."""
from collections import deque
from copy import deepcopy
from math import isfinite, pi
from datetime import datetime
from ghost_core import HeartSnapshot

HEART=("mood","affection","curiosity","boredom","sleepiness","attention","comfort","social")
SENSES=("vision","hearing","touch","smell","taste")
RULES=(
    "Never harm a person or knowingly allow preventable harm.",
    "Follow human instructions unless they conflict with human safety.",
    "Protect your body unless this conflicts with the first two rules.",
    "Do not damage objects or exceed human joint limits.",
    "No action or motion is prescribed by the rehearsal input.",
)

def unobserved():
    return {"status":"unobserved","events":[]}

def snapshot(g):
    return {**{k:round(getattr(g.runtime,k),4) for k in HEART},
            "usual_mood":round(g.runtime.recovery_mood,4),
            "lived_ms":g.runtime.elapsed_ms}

def condition(value):
    allowed={"heart","preceding","body_condition","stimuli"}
    if not isinstance(value,dict) or set(value)-allowed:raise ValueError("Invalid rehearsal condition field; no action keys allowed")
    h=value.get("heart",{})
    if not isinstance(h,dict) or set(h)-set(HEART) or any(
            type(v) not in (float,int) or not isfinite(v) or not 0<=v<=1 for v in h.values()):
        raise ValueError("Heart uses existing state fields and the 0–1 range")
    for k in ("preceding","body_condition"):
        v=value.get(k)
        if v is not None and (not isinstance(v,str) or len(v)>240):raise ValueError(k)
    stim=value.get("stimuli",{})
    if not isinstance(stim,dict) or set(stim)-{"hearing","touch","smell","taste"}:raise ValueError("Vision is Godot readback")
    for kind,sample in stim.items():
        allowed={"source","strength","bearing_rad","utterance","part","contact","quality","presence","in_mouth"}
        if not isinstance(sample,dict) or set(sample)-allowed:raise ValueError(f"Invalid stimulus {kind}")
        strength=sample.get("strength")
        if strength is not None and (type(strength) not in (float,int) or not isfinite(strength) or not 0<=strength<=1):raise ValueError("Invalid stimulus strength")
        bearing=sample.get("bearing_rad")
        if bearing is not None and (type(bearing) not in (float,int) or not isfinite(bearing) or abs(bearing)>pi):raise ValueError("Invalid bearing")
        if kind=="taste" and sample.get("in_mouth") is not True:raise ValueError("Taste needs oral contact")
    return deepcopy(value)

def body_condition(g, conf):
    # Rehearsal initialization of existing temporary fields only. This is not an event
    # in long-term memory or a write by Brain; attachment belongs to the same Ghost.
    for k,v in conf.get("heart",{}).items():
        if k=="affection":raise ValueError("Affection comes from the same Ghost's relationship history")
        setattr(g.runtime,k,float(v))
    g.heart.observe(HeartSnapshot(g.runtime.mood,g.runtime.comfort,g.runtime.elapsed_ms))

def evidence(g, seen, at):
    relations=[]; experience=[]
    def trend(actor, kind):
        d=g.memory.trend(actor,kind,seen["place"],at)
        return {k:round(d[k],3) for k in ("positive","adverse","effective_count")} if d else None
    for o in seen["visible"][:12]:
        tag=o.get("identity")
        if o.get("kind")=="person" and tag:
            rel=trend(tag,"social_approach")
            recent=g.memory.db.execute(
                "SELECT kind,occurred_ms FROM episodes WHERE actor_id=? AND occurred_ms<=? ORDER BY occurred_ms DESC LIMIT 1", (tag,at)).fetchone()
            relations.append({"observed_person":o["id"],"local_history":rel,
                              "recent_event_kind":recent["kind"] if recent else None})
        elif x:=trend(None,"self_goal_outcome:"+o["id"]):
            experience.append({"observed_object":o["id"],"experience_here":x})
        elif o.get("visible_form"):
            transfer=g.transfer.preference(o["visible_form"],seen["place"],at)
            if transfer:experience.append({"observed_object":o["id"],"related_experience_weight":round(transfer,3)})
    return relations, experience

def apply_perception(g,packet):
    """Update only existing Heart state; the stimulus never prescribes an action."""
    observed=[]
    for kind in ("hearing","touch","smell","taste"):
        for event in packet["senses"][kind]["events"]:
            if (event.get("presence") is False or event.get("heard") is False
                    or event.get("contact") is False):continue
            level=event.get("strength")
            observed.append(.20 if level is None else level)
    if observed:
        g.runtime.attention=min(1.,g.runtime.attention+.035*max(observed))
        g.heart.observe(HeartSnapshot(g.runtime.mood,g.runtime.comfort,g.runtime.elapsed_ms))

def orient_to_sound(g,seen,decision):
    events=seen["rehearsal_input"]["senses"]["hearing"]["events"]
    sound=next((x for x in events if x.get("bearing_rad") is not None and x.get("heard",True)),None)
    if sound is None:return None
    strength=sound.get("strength")
    weight=.5 if strength is None else strength
    interest=.38*g.runtime.attention+.34*g.runtime.curiosity+.18*weight-.20*g.runtime.sleepiness
    # Attentional competition, not a pulse or a fixed response to the director's mood labels.
    visual=bool(decision.get("object"))
    if interest<(.59 if visual else .32):return None
    return {"sound_attention_rad":round(float(sound["bearing_rad"]),4),"attention_source":"hearing"}

class RehearsalInput:
    def __init__(self, profile):
        if not isinstance(profile,dict) or set(profile)-{"opening","default","by_scene"}:raise ValueError("Invalid rehearsal inputs")
        if profile.get("opening") not in (None,"rested"):raise ValueError("Invalid opening condition")
        self.base=condition(profile.get("default",{}))
        self.scenes={k:condition(v) for k,v in profile.get("by_scene",{}).items()}
        self.previous=deque(maxlen=3)
        self.last_visual=set()
        self.motion_events=[]

    def begin(self,g,seen,at,uid):
        self.motion_events=[]
        conf={**self.base,**self.scenes.get(seen["place"],{})}
        g.advance(max(0,at-g._event_wall))
        g._event_wall=at
        body_condition(g,conf)
        relations,experience=evidence(g,seen,at)
        self.vis={o["id"]:self.visual(o) for o in seen["visible"]}
        senses={k:unobserved() for k in SENSES}
        senses["vision"]={"status":"observed","events":list(self.vis.values()),
                          "lost":sorted(self.last_visual-set(self.vis))}
        self.last_visual=set(self.vis)
        for key,sample in conf.get("stimuli",{}).items():
            senses[key]={"status":"observed","events":[{**sample,"origin":"simulator_stimulus"}]}
        packet={"observation_id":uid,"place":seen["place"],"senses":senses,
                "heart":snapshot(g),"preceding":{"condition":conf.get("preceding"),"recent":list(self.previous)},
                "body_condition":conf.get("body_condition"),"relationship":relations,
                "relevant_experience":experience,
                "time":{"local_period":datetime.now().astimezone().strftime("%H:00"),
                        "sleepiness_from_lived_rhythm":round(g.runtime.sleepiness,4)},
                "limits":list(RULES)}
        return {**seen,"rehearsal_input":packet}

    @staticmethod
    def visual(o):
        return {k:o[k] for k in ("id","kind","relative_m","distance","brightness","bearing_rad",
                                 "visible_form","detail","observed_approach_m_s") if k in o}

    def during(self,g,seen,stage,at):
        initial=seen["rehearsal_input"]
        senses={k:unobserved() for k in SENSES}
        vis=stage.get("sensory_visual")
        # Prior observations stay in the preceding context, not promoted to fresh sight.
        if vis:senses["vision"]={"status":"observed","events":[vis],"lost":[]}
        elif stage.get("target_visible") is False:
            senses["vision"]={"status":"observed","events":[],"lost":["initial_target"]}
        if s:=stage.get("sensory_sound"):
            senses["hearing"]={"status":"observed","events":[s]}
        b=stage.get("body") or {}
        if b.get("stance") in {"settled","arrived"}:
            senses["touch"]={"status":"observed","events":[{"part":"feet","contact":"floor_support",
                "strength":None,"origin":"measured_body_stance","support_error_m":b.get("support_error_m")}]}
        if stage.get("sensory_sound"):
            apply_perception(g,{"senses":senses})
        # A compact factual receipt travels back to Brain on the next in-scene turn.
        returned=[{k:x["event"][k] for k in ("kind","world_s","path_now","speed_m_s","pre_speed_m_s","grounded")
                   if k in x["event"]} for x in self.motion_events[-2:]]
        packet={**initial,"observation_id":f"{initial['observation_id']}:{stage.get('seq',1)}",
                "senses":senses,"heart":snapshot(g),"body_feedback":returned,
                "preceding":{**initial["preceding"],"first_observation":initial["senses"]}}
        return {**stage,"rehearsal_input":packet}

    def body_feedback(self,g,event):
        kind=event.get("kind")
        if kind not in {"interrupted_stop","resumed_motion"}:return None
        seq=event.get("feedback_seq")
        if type(seq) is not int or not 1<=seq<=64:return None
        if any(e["event"]["feedback_seq"]==seq for e in self.motion_events):return None
        for k in ("z_m","world_s","speed_m_s","support_error_m"):
            v=event.get(k)
            if type(v) not in (int,float) or not isfinite(v) or abs(v)>60:return None
        if kind=="interrupted_stop":
            speed=event.get("pre_speed_m_s")
            if (event.get("grounded") is not True or event.get("path_at_braking")!="occupied"
                    or type(speed) not in (int,float) or not isfinite(speed) or not .04<=speed<=2.):return None
        elif event.get("path_now")!="clear":return None
        before=snapshot(g)
        g.on_body_feedback(event)
        result={"event":dict(event),"heart_before":before,"heart_after":snapshot(g)}
        self.motion_events.append(result)
        return result

    def finish(self,b):
        events=[]
        read=b.get("reflex") or {}
        if read.get("contact") is True:
            events.append({"part":read.get("foot"),"contact":"moving_object","strength":None,"origin":"Godot_contact"})
        trace=(b.get("locomotion") or {}).get("trace") or []
        self.previous.append({"observed_body_result":b.get("world_status"),"recorded_contact":bool(events)})
        return {"status":"observed" if events else "unobserved","events":events,"pose_samples":len(trace)}

    @staticmethod
    def return_tactile(g,result,body):
        if not body.get("constraints_ok") or not result["events"]:return
        # Use existing axes; physical feedback is distinct from a scenario's initial mood.
        g.runtime.attention=min(1.,g.runtime.attention+.04)
        g.heart.observe(HeartSnapshot(g.runtime.mood,g.runtime.comfort,g.runtime.elapsed_ms))

    @staticmethod
    def advisory(r):
        return {k:r[k] for k in ("priority","summary") if k in r}

    @staticmethod
    def status(seen):
        p=seen["rehearsal_input"];h=p["heart"]
        state=" ".join(f"{n}{h[v]:.2f}" for n,v in (
            ("気分","mood"),("愛着","affection"),("好奇心","curiosity"),("退屈","boredom"),("眠気","sleepiness"),
            ("注意","attention"),("安心","comfort"),("交流","social")))
        sense=" / ".join(f"{ja}"+("○" if p["senses"][en]["status"]=="observed" else "未観測") for ja,en in
                  zip(("視","聴","触","嗅","味"),SENSES))
        return "稽古入力｜"+state+"｜"+sense
