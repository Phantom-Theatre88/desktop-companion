"""Same-Ghost readback of a requested vantage, never a claim of gait."""
import math

def ids(seq):
    if not isinstance(seq,list) or len(seq)>40 or any(
            not isinstance(x,str) or not x or len(x)>100 for x in seq):
        return None
    return set(seq)

def result(command,actual,sample,unassisted):
    goal={"purpose":command.get("purpose",""),"observed_target":command.get("object","")}
    sample=sample if isinstance(sample,dict) else {}
    status=actual.get("world_status")
    if not unassisted or status=="viewpoint_guarded" or sample.get("intervened") is True:
        return {**goal,"status":"guarded","gained_observations":[]}
    support=sample.get("support_geometry",{})
    if (actual.get("constraints_ok") is not True or status!="viewpoint_shifted"
            or support.get("persisted_position") is not True
            or support.get("slide_or_unverified") is not False):
        return {**goal,"status":"no_confirmed_position_change","gained_observations":[]}
    horizontal=math.hypot(support["root_delta_m"][0],support["root_delta_m"][2])
    sight=actual.get("viewpoint")
    sight=sight if isinstance(sight,dict) else {}
    prior,after=ids(sight.get("before_ids")),ids(sight.get("after_ids"))
    measured={"horizontal_shift_m":round(horizontal,4),"gained_observations":[]}
    if horizontal<.012 or sight.get("sight_sampled") is not True or prior is None or after is None:
        return {**goal,**measured,"status":"new_view_unconfirmed"}
    gained=sorted(after-prior)
    return {**goal,**measured,"status":"new_visual_evidence" if gained else "changed_position_no_new_object",
            "gained_observations":gained}
