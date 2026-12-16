"""Assess a person-directed goal independently of plans or commanded steps."""
from math import isfinite, hypot
from nerva.step_evidence import step_effect

def within(value,lo,hi):
    return type(value) in (float,int) and isfinite(value) and lo<=value<=hi

def speaker_effect(command, actual, intervention):
    target=command.get("object")
    if (command.get("intent")!="reach_speaker" or not target
            or any(command.get(k)!=actual.get(k) for k in ("id","step","object"))
            or actual.get("constraints_ok") is not True):
        return None
    res={"intended":"reach_observed_speaker","target":target}
    p=actual.get("speaker_readback")
    if not isinstance(p,dict) or p.get("target")!=target:
        return {**res,"state":"unconfirmed","reason":"speaker_readback_unmatched"}
    if intervention!="none_reported" or p.get("guard") in ("body_off","body_protection"):
        return {**res,"state":"blocked","reason":"speaker_lost" if p.get("state")=="speaker_lost"
                else (p.get("guard") or intervention)}
    if p.get("state") not in ("arrived","already_near"):
        return {**res,"state":"not_achieved","reason":p.get("state","no_arrival_evidence")}
    origin=p.get("start_range_m")
    final=p.get("final_range_m")
    movement=p.get("body_net_m")
    if (not within(origin,0,3) or not within(final,.52,.69)
            or not isinstance(movement,list) or len(movement)!=2 or not all(within(x,-3,3) for x in movement)
            or p.get("visible") is not True or not within(p.get("settled_s"),.25,3)):
        return {**res,"state":"unconfirmed","reason":"arrival_not_observed_at_rest"}
    readings=p.get("steps",[])
    if not isinstance(readings,list) or len(readings)>24:
        return {**res,"state":"unconfirmed","reason":"invalid_footfall_evidence"}
    steps=[]
    for reading in readings:
        if not isinstance(reading,dict):return {**res,"state":"unconfirmed"}
        c={**command,"intent":"step_effect","step_goal":{"count":1,"direction":"forward"}}
        e=step_effect(c,{**actual,"step_readback":reading},"none_reported")
        if not e or e.get("state")!="achieved":
            return {**res,"state":"not_achieved","reason":"approach_footfall_unconfirmed"}
        steps.append(e)
    net=hypot(*movement)
    if p["state"]=="already_near":
        if net>.01 or steps:return {**res,"state":"unconfirmed","reason":"already_near_but_motion_detected"}
        return {**res,"state":"achieved","already_near":True,"final_range_m":round(final,3),"footfalls":0}
    if not steps or net<.035:
        return {**res,"state":"not_achieved","reason":"speaker_motion_is_not_akari_motion"}
    return {**res,"state":"achieved","final_range_m":round(final,3),"body_travel_m":round(net,3),
            "footfalls":len(steps),"start_range_m":round(origin,3)}
