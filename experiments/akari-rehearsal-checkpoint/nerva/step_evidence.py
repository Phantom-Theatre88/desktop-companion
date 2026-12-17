"""Independent kinematic evidence of one supported, retained footfall.

The witness observes an ankle, toe pivot and tip per foot at real times.
It is not a gait generator, foot-pressure estimator, or claim of naturalness.
"""
from math import hypot, isfinite

SIDES=("left","right")
ON=.013
CLEAR=.025
SLIP=.015

def number(x,low,high):
    return type(x) in (float,int) and isfinite(x) and low<=x<=high

def vector(v, lim):
    return isinstance(v,list) and len(v)==3 and all(number(x,-lim,lim) for x in v)

def sample(row):
    if not isinstance(row,dict) or not number(row.get("t"),0,30) or not vector(row.get("hip"),3):
        return False
    return all(isinstance(row.get(s),dict) and vector(row[s].get("gaps"),1)
               and vector(row[s].get("ankle"),3) and vector(row[s].get("toe"),3) for s in SIDES)

def contact(frame, side):
    gaps=frame[side]["gaps"]
    return min(gaps)>=-.012 and min(gaps)<=ON

def release(frame, side):
    return min(frame[side]["gaps"])>=CLEAR

def drift(x,y,side):
    return hypot(x[side]["toe"][0]-y[side]["toe"][0], x[side]["toe"][2]-y[side]["toe"][2])

def step_effect(command, actual, intervention):
    goal=command.get("step_goal")
    if (command.get("intent")!="step_effect" or not isinstance(goal,dict)
            or type(goal.get("count")) is not int or goal["count"]!=1 or goal.get("direction") not in ("forward","back")
            or any(actual.get(k)!=command.get(k) for k in ("step","id","object"))
            or actual.get("constraints_ok") is not True):
        return None
    result={"intended":"single_supported_footfall","direction":goal["direction"],"count":1}
    raw=actual.get("step_readback")
    if not isinstance(raw,dict) or raw.get("direction")!=goal["direction"]:
        return {**result,"state":"unconfirmed","reason":"missing_matched_step_readback"}
    if intervention!="none_reported" or raw.get("guard") in ("body_off","body_protection"):
        return {**result,"state":"blocked","reason":raw.get("guard") or intervention}
    trace=raw.get("frames")
    final=raw.get("retained")
    if (not isinstance(trace,list) or not 5<=len(trace)<=88 or not all(sample(r) for r in trace)
            or not sample(final) or not all(0 < b["t"]-a["t"] <= .16 for a,b in zip(trace,trace[1:]))
            or not 0 <= final["t"]-trace[-1]["t"] <= .16):
        return {**result,"state":"unconfirmed","reason":"missing_floor_samples"}
    start=trace[0]
    axis=1 if goal["direction"]=="forward" else -1
    clearance={s:round(max(min(f[s]["gaps"]) for f in trace),4) for s in SIDES}
    advance=axis*(final["hip"][2]-start["hip"][2])
    physical={"samples":len(trace),"hip_advance_m":round(advance,4),"whole_foot_clearance_m":clearance,
              "floor_contact":"geometry_only"}
    prior=raw.get("learned_reference")
    if isinstance(prior,dict) and prior.get("role")=="phase_confirmation_prior_not_replay":
        physical["learned_reference"]=prior
    if raw.get("controller")!="active":
        return {**result,**physical,"state":"not_achieved","reason":raw.get("controller_reason") or "no_continuous_step_controller"}
    if raw.get("controller_reason"):
        return {**result,**physical,"state":"not_achieved","reason":raw["controller_reason"]}
    if not all(contact(start,s) and contact(final,s) for s in SIDES):
        return {**result,**physical,"state":"not_achieved","reason":"two_supported_endpoints_not_verified"}
    if any(min(f[s]["gaps"])<-.012 for f in [*trace,final] for s in SIDES):
        return {**result,**physical,"state":"not_achieved","reason":"floor_penetration"}
    spans={s:[] for s in SIDES}
    for s in SIDES:
        begun=None
        last_clear=None
        for f in trace:
            if release(f,s):
                if begun is None:begun=f
                last_clear=f
            elif contact(f,s) and begun is not None:
                if last_clear["t"]-begun["t"]>=.040:
                    spans[s].append((begun,f))
                begun=last_clear=None
        if begun is not None:
            return {**result,**physical,"state":"not_achieved","reason":"unconfirmed_landing"}
    if sum(map(len,spans.values()))!=1:
        return {**result,**physical,"state":"not_achieved","reason":"not_exactly_one_release_and_landing"}
    swung=next(s for s in SIDES if spans[s])
    support=next(s for s in SIDES if s!=swung)
    lift,land=spans[swung][0]
    segment=[f for f in trace if lift["t"]<=f["t"]<=land["t"]]
    max_slip=max(drift(start,f,support) for f in [*trace,final])
    if max_slip>SLIP or not all(contact(f,support) for f in segment):
        return {**result,**physical,"state":"not_achieved","reason":"support_slipped_or_released"}
    foot=axis*(final[swung]["toe"][2]-start[swung]["toe"][2])
    if foot<.025 or advance<.018 or drift(land,final,swung)>SLIP:
        return {**result,**physical,"state":"not_achieved","reason":"requested_progress_not_retained"}
    return {**result,**physical,"state":"achieved","swing_foot":swung,"support_foot":support,
            "foot_advance_m":round(foot,4),"support_drift_m":round(max_slip,4)}
