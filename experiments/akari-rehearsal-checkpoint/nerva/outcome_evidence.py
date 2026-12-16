"""Convert existing Character readbacks into evidence for the single Ghost.

World observations, Ghost decisions and NERVA guard interventions are not
interchangeable. Missing measurements never become credit for an action.
"""
from math import isfinite


def mapping(value):
    return value if isinstance(value, dict) else {}


def measured(value, low, high):
    return round(value, 3) if type(value) in (float, int) and isfinite(value) and low <= value <= high else None


def gaze_readback(command, actual, intervention):
    """Send measured neck orientation, not a guessed eye fixation."""
    from math import pi, remainder
    target=command.get("object")
    if (command.get("intent")!="inspect" or not target or actual.get("object")!=target
            or actual.get("id")!=command.get("id") or actual.get("step")!=command.get("step")
            or actual.get("constraints_ok") is not True or intervention!="none_reported"
            or actual.get("world_status") not in {"observed","not_aligned"}):
        return None
    head,asked=actual.get("head_yaw"),actual.get("requested_yaw")
    if not all(type(x) in (float,int) and isfinite(x) and abs(x)<=pi+.00001 for x in (head,asked)):
        return None
    error=abs(remainder(head-asked,2*pi))
    return {"target":target,"head_yaw_rad":round(head,4),"target_yaw_rad":round(asked,4),
            "yaw_error_rad":round(error,4),
            "aligned":error<.18 and actual["world_status"]=="observed"}


def evidence(command, actual):
    status = actual.get("world_status")
    reflex = mapping(actual.get("reflex"))
    gaze = mapping(actual.get("cart_gaze"))
    scope = mapping(actual.get("scope_outcome"))
    unfamiliar = mapping(actual.get("unfamiliar_outcome"))
    motion = mapping(actual.get("locomotion"))
    free = mapping(actual.get("free_motion"))
    blocked = mapping(motion.get("encounter_stop"))
    live = mapping(actual.get("daily_motion"))
    revision = mapping(live.get("revision"))
    prop = mapping(live.get("room_prop"))
    witnessed_prop = mapping(prop.get("observed"))
    evidence_of_prop = {k:witnessed_prop[k] for k in ("id","relative_m","optics")
                       if k in witnessed_prop} if witnessed_prop.get("visibility")=="visible" else {}
    applied = revision.get("action") in {"observe","withdraw"} and measured(revision.get("applied_s"),0,75) is not None

    if status == "cart_reflex" or reflex.get("source") == "protective_reflex" or gaze.get("movement_source") == "protective_reflex":
        intervention = "protective_reflex"
    elif status == "viewpoint_guarded" or live.get("guard") is True or scope.get("guard_intervened") is True or unfamiliar.get("interlock") in ("lost_target", "physical_barrier", True):
        intervention = "safety_interlock"
    else:
        intervention = "none_reported"

    travel = measured(free.get("distance") if free else motion.get("distance_advanced_m"), -.05, 1.)
    steps = measured((free or motion).get("footfalls"), 0, 100)
    cue_at = measured(blocked.get("signal_s"), 0, 75)
    stop_delay = measured(blocked.get("stop_s"), 0, 75)
    if cue_at is None and prop:
        cue_at=measured(prop.get("block_s"),0,75)
        settled_at=measured(prop.get("settled_s"),0,75)
        if cue_at is not None and settled_at is not None and settled_at>=cue_at:
            stop_delay=round(settled_at-cue_at,3)
    if status == "path_interrupted":
        event = "route_interrupted"
    elif status in {"occluded", "observed"}:
        event = "target_" + status
    elif unfamiliar.get("changed") is True or applied:
        event = "premise_changed"
    else:
        event = "none_reported"

    stopped = command.get("stopped")
    choice = "continuing_or_idle"
    if command.get("intent") == "protective_hold":
        choice = "ghost_protection"
    elif isinstance(stopped, str) and stopped:
        if command.get("reason") == "object_no_longer_perceived":
            choice = "ghost_withdrew_unseen_goal"
        elif command.get("intent") in {"sleep", "drowsy"}:
            choice = "ghost_rest"
        else:
            choice = "changed_goal"

    if applied:
        choice="ghost_withdrew_during_motion" if revision["action"]=="withdraw" else "ghost_observed_during_motion"
        if revision["action"]=="withdraw":
            stopped=command.get("object")
    if intervention != "none_reported":
        credit = "intervened"
    elif actual.get("constraints_ok") is not True:
        credit = "unconfirmed"
    elif status == "approached" and travel is not None and travel >= .035 and steps and steps >= 1:
        credit = "self_performed"
    elif status in {"observed","acknowledged","cart_avoided","cart_watched"}:
        credit = "observed_result"
    else:
        credit = "not_established"
    world={"status":status,"event":event,"signal_s":cue_at,"stop_delay_s":stop_delay}
    if evidence_of_prop:
        world["obstacle_observed"]=evidence_of_prop
    if type(prop.get("contact")) is bool:
        world["contact_observed"]=prop["contact"]
    return {
        "world": world,
        "body": {"travel_m": travel, "footfalls": steps, "hold_observed": actual.get("hold_observed") is True},
        "ghost": {"choice": choice, "withdrawn_target": stopped[:100] if isinstance(stopped, str) and stopped else None},
        "motion_observations": int(live["observations"]) if type(live.get("observations")) is int and 0<=live["observations"]<=12 else None,
        "motion_revision": {"action":revision["action"],"while_moving":revision.get("while_moving") is True,
                            "observed_target":str(revision["observed_target"])[:100] if isinstance(revision.get("observed_target"),str) else None,
                            "observed_s":measured(revision.get("observed_s"),0,75),
                            "applied_s":measured(revision.get("applied_s"),0,75)} if applied else None,
        "intervention": intervention,
        "credit": credit,
    }


def for_ghost(actual, receipt):
    """Keep the physical evidence, but do not teach success on a guard assist."""
    if receipt["intervention"] == "none_reported":
        return actual
    status = actual.get("world_status")
    if status == "approached":
        free = mapping(actual.get("free_motion"))
        safe = {**actual, "world_status":"body_unavailable"}
        if free:
            safe["free_motion"] = {**free, "result":"body_unavailable"}
        return safe
    if status in {"cart_avoided","cart_watched"}:
        return {**actual, "world_status":"cart_reflex"}
    if status in {"observed","acknowledged"}:
        return {**actual, "world_status":"not_aligned"}
    return actual
