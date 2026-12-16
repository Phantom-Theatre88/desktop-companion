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
    if (command.get("intent")!="inspect" or command.get("gaze_mode")=="ocular" or not target or actual.get("object")!=target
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


def inspection_effect(command, actual, intervention):
    """Compare one existing intent to its observable effect, not just pose activity."""
    target=command.get("object")
    if command.get("intent")!="inspect" or not target:
        return None
    if (actual.get("id")!=command.get("id") or actual.get("step")!=command.get("step")
            or actual.get("object")!=target or actual.get("constraints_ok") is not True):
        return None
    result={"intended":"see_target","target":target}
    if intervention!="none_reported":
        return {**result,"state":"blocked","reason":intervention}
    status=actual.get("world_status")
    if command.get("gaze_mode")=="ocular":
        raw=mapping(actual.get("ocular_readback"))
        eyes={}
        for key in ("leftEye","rightEye"):
            row=mapping(raw.get(key))
            error=measured(row.get("error_rad"),0,3.142)
            turned=measured(row.get("deflection_rad"),0,.36)
            if error is None or turned is None:
                return {**result,"state":"unconfirmed","reason":"missing_eye_measurement"}
            eyes[key]={"error_rad":error,"deflection_rad":turned}
        result["eyes"]=eyes
        if status=="occluded":
            return {**result,"state":"not_achieved","reason":"target_occluded"}
        if status=="not_aligned" or any(row["error_rad"]>=.09 for row in eyes.values()):
            return {**result,"state":"not_achieved","reason":"ocular_range" if
                    any(row["deflection_rad"]>=.345 for row in eyes.values()) else "view_not_aligned"}
        relative=mapping(actual.get("inspection_view")).get("relative_m")
        if status!="observed" or not isinstance(relative,list) or len(relative)!=3 or any(
                type(x) not in (int,float) or not isfinite(x) or abs(x)>100 for x in relative):
            return {**result,"state":"unconfirmed","reason":"missing_sensory_evidence"}
        return {**result,"state":"achieved","observed_relative_m":[round(x,4) for x in relative]}
    if status=="occluded":
        return {**result,"state":"not_achieved","reason":"target_occluded"}
    if status=="not_aligned":
        return {**result,"state":"not_achieved","reason":"view_not_aligned"}
    gaze=gaze_readback(command,actual,intervention)
    relative=mapping(actual.get("inspection_view")).get("relative_m")
    if (not gaze or not gaze["aligned"] or not isinstance(relative,list) or len(relative)!=3
            or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>100 for x in relative)):
        return {**result,"state":"unconfirmed","reason":"missing_sensory_evidence"}
    return {**result,"state":"achieved","observed_relative_m":[round(x,4) for x in relative],
            "yaw_error_rad":gaze["yaw_error_rad"]}


def endpoint_effect(command, actual, intervention):
    from math import hypot
    goal=mapping(command.get("endpoint_effect"))
    if command.get("intent")!="body_effect" or not goal:
        return None
    if (actual.get("id")!=command.get("id") or actual.get("step")!=command.get("step")
            or actual.get("constraints_ok") is not True):
        return None
    part,direction=goal.get("part"),goal.get("direction")
    if goal.get("relation")=="near_opposing_surfaces":
        relation="near_opposing_surfaces"
        target=command.get("object")
        if not target or actual.get("object")!=target or part not in ("leftHand","rightHand"):
            return None
        evidence={"intended":relation,"part":part,"target":target,
                  "meaning":"two_fingertip_proxy_distances_only"}
        if intervention!="none_reported":
            return {**evidence,"state":"blocked","reason":intervention}
        raw=mapping(actual.get("endpoint_result"))
        if (raw.get("part"),raw.get("object"),raw.get("relation"))!=(part,target,relation):
            return {**evidence,"state":"unconfirmed","reason":"missing_or_mismatched_result"}
        state=raw.get("state")
        n=raw.get("observed_face_count")
        if type(n) is int and 0<=n<=6:
            evidence["observed_face_count"]=n
        if state in ("guarded","target_lost","unavailable","opposing_faces_not_available","no_progress"):
            return {**evidence,"state":"blocked" if state=="guarded" else "not_achieved","reason":state}
        ends=mapping(raw.get("endpoints"))
        if state!="measured" or set(ends)!={"thumb","index"}:
            return {**evidence,"state":"unconfirmed","reason":"missing_measurement"}
        for sample in ends.values():
            if not isinstance(sample,dict):
                return {**evidence,"state":"unconfirmed","reason":"invalid_geometry"}
            before,after=sample.get("before_m"),sample.get("after_m")
            if measured(before,0.,50.) is None or measured(after,0.,50.) is None or after>before+.0001:
                return {**evidence,"state":"unconfirmed","reason":"invalid_geometry"}
        return {**evidence,"state":"achieved" if all(s["after_m"]<=.002 for s in ends.values()) else "not_achieved",
                "proxy_remaining_m":{digit:round(sample["after_m"],5) for digit,sample in ends.items()}}
    if goal.get("relation")=="near_surface":
        target=command.get("object")
        if not target or actual.get("object")!=target or part not in ("leftHand","rightHand"):
            return None
        result={"intended":"near_surface","part":part,"target":target}
        if intervention!="none_reported":
            return {**result,"state":"blocked","reason":intervention}
        raw=mapping(actual.get("endpoint_result"))
        if (raw.get("part"),raw.get("object"),raw.get("relation"))!=(part,target,"near_surface"):
            return {**result,"state":"unconfirmed","reason":"missing_or_mismatched_result"}
        state=raw.get("state")
        if state in ("guarded","target_lost","unavailable"):
            return {**result,"state":"blocked" if state=="guarded" else "not_achieved","reason":state}
        before,after=raw.get("gap_before_m"),raw.get("gap_after_m")
        if (state not in ("near_surface","gap_reduced","no_progress")
                or measured(before,0.,50.) is None or measured(after,0.,50.) is None
                or after>before or (state=="near_surface" and after>.006)):
            return {**result,"state":"unconfirmed","reason":"invalid_geometry"}
        return {**result,"state":"achieved" if state=="near_surface" else "not_achieved",
                "gap_before_m":round(before,4),"gap_after_m":round(after,4),
                "meaning":"fingertip_proxy_distance_only"}
    result={"intended":"shift_body_landmark","part":part,"direction":direction}
    if intervention!="none_reported":
        return {**result,"state":"blocked","reason":intervention}
    raw=mapping(actual.get("endpoint_result"))
    if raw.get("part")!=part or raw.get("direction")!=direction:
        return {**result,"state":"unconfirmed","reason":"missing_or_mismatched_result"}
    if raw.get("state")=="guarded":
        return {**result,"state":"blocked","reason":"body_guard"}
    if raw.get("state")=="unavailable":
        return {**result,"state":"not_achieved","reason":"body_unavailable"}
    delta=raw.get("delta_m")
    if (raw.get("state")!="measured" or not isinstance(delta,list) or len(delta)!=3
            or any(type(x) not in (int,float) or not isfinite(x) or abs(x)>.1 for x in delta)
            or part not in {"leftHand","rightHand","leftToes","rightToes"}
            or direction not in {"up","down","forward","back"}):
        return {**result,"state":"unconfirmed","reason":"missing_measurement"}
    axis=1 if direction in {"up","down"} else 2
    signed=delta[axis]*(-1 if direction in {"down","back"} else 1)
    lateral=hypot(*(x for i,x in enumerate(delta) if i!=axis))
    goal_m=.004 if part.endswith("Toes") else .012
    ok=abs(signed-goal_m)<=goal_m*.45 and lateral<=max(.004,goal_m*.65)
    return {**result,"state":"achieved" if ok else "not_achieved",
            "actual_delta_m":[round(x,5) for x in delta],"goal_m":goal_m}


def joint_sense_readback(command, actual, intervention):
    """One terminal receipt for an issued sensory request. No claimed motion without a measured delta."""
    part=command.get("body_sense_part")
    if command.get("intent")!="sense_body" or not part:
        return None
    if (actual.get("id")!=command.get("id") or actual.get("step")!=command.get("step")
            or actual.get("constraints_ok") is not True):
        return None
    raw=mapping(actual.get("joint_sense_result"))
    if intervention!="none_reported":
        return {"part":part,"state":"guarded"}
    if raw.get("part")!=part:
        return {"part":part,"state":"unverified"}
    state=raw.get("state")
    if state in {"unavailable","guarded"}:
        return {"part":part,"state":state}
    q=raw.get("rotation_delta")
    if (state!="measured" or not isinstance(q,list) or len(q)!=4
            or any(type(x) not in (float,int) or not isfinite(x) or abs(x)>1.0001 for x in q)):
        return {"part":part,"state":"unverified"}
    norm=sum(x*x for x in q)
    magnitude=sum(x*x for x in q[:3])
    if not .999<=norm<=1.001 or not .000001<=magnitude<=.0016:
        return {"part":part,"state":"unverified"}
    return {"part":part,"state":"measured","rotation_delta":[round(x,7) for x in q]}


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
    applied = (revision.get("action")=="withdraw" or
               (revision.get("action")=="observe" and isinstance(revision.get("observed_target"),str)
                and bool(revision["observed_target"]))) and measured(revision.get("applied_s"),0,75) is not None

    endpoint=mapping(actual.get("endpoint_result"))
    goal=mapping(command.get("endpoint_effect"))
    arm_blocked=(command.get("intent")=="body_effect" and bool(command.get("object"))
                 and all(actual.get(k)==command.get(k) for k in ("id","step","object"))
                 and endpoint.get("part")==goal.get("part") and endpoint.get("object")==command.get("object")
                 and endpoint.get("relation")==goal.get("relation")
                 and endpoint.get("state")=="guarded" and endpoint.get("guard_reason")=="arm_clearance")
    if status == "cart_reflex" or reflex.get("source") == "protective_reflex" or gaze.get("movement_source") == "protective_reflex":
        intervention = "protective_reflex"
    elif arm_blocked or status == "viewpoint_guarded" or live.get("guard") is True or scope.get("guard_intervened") is True or unfamiliar.get("interlock") in ("lost_target", "physical_barrier", True):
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
        choice="ghost_withdrew_during_motion" if revision["action"]=="withdraw" else "ghost_requested_observation_during_motion"
        if revision["action"]=="withdraw":
            stopped=command.get("object")
            if intervention!="none_reported" and revision.get("while_moving") is False:
                choice="ghost_withdrew_after_protective_stop"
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
    if arm_blocked:
        world["physical_limit"]="arm_clearance"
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



def hand_contact_readback(command, body, seen, intervention):
    """Report geometry only; a proximity receipt cannot prove touch or grasp."""
    effect=command.get("endpoint_effect") or {}
    side={"leftHand":"leftIndexTipProxy","rightHand":"rightIndexTipProxy"}.get(effect.get("part"))
    if (side is None or command.get("intent")!="body_effect" or intervention!="none_reported"
            or body.get("constraints_ok") is not True or any(body.get(k)!=command.get(k) for k in ("id","step","object"))):
        return []
    witnessed={x.get("id") for x in seen.get("visible",[]) if x.get("visibility")=="visible"}
    rows=body.get("hand_contact_samples")
    if not isinstance(rows,list):return []
    result=[]
    for row in rows[:16]:
        if not isinstance(row,dict) or row.get("part")!=side or not isinstance(row.get("object"),str) or row["object"] not in witnessed:continue
        gap=measured(row.get("gap_m"),-.25,4.)
        if gap is None:continue
        state="surface_proxy" if abs(gap)<=.006 else ("penetrating" if gap<0. else "separated")
        result.append({"object":row["object"],"part":side,"gap_m":gap,"state":state,"force_n":None})
    return result

def physical_hand_readback(command, body, intervention):
    """Evidence for the active observed object, not credit for the intended act."""
    goal=mapping(command.get("endpoint_effect"))
    side={"leftHand":"left","rightHand":"right"}.get(goal.get("part"))
    target=command.get("object")
    if (not target or side is None or command.get("intent")!="body_effect"
            or goal.get("relation") not in ("near_surface","near_opposing_surfaces")
            or intervention!="none_reported" or body.get("constraints_ok") is not True
            or any(body.get(k)!=command.get(k) for k in ("id","step","object"))):
        return None
    row=mapping(body.get("physical_hand_sample"))
    if (row.get("action"),row.get("object"),row.get("side"),row.get("step"))!=(command.get("id"),target,side,command.get("step")):
        return None
    frame,row_step=row.get("physics_frame"),row.get("step")
    stamp=body.get("finish_physics_frame")
    if not all(type(x) is int for x in (frame,stamp,row_step)) or frame<1 or not 0<=stamp-frame<=4:
        return None
    a,b=row.get("thumb_contact"),row.get("index_contact")
    if type(a) is not bool or type(b) is not bool:
        return None
    state=row.get("state")
    if state not in ("unconfirmed","opposing_contact","contact_uncertain","opposition_lost"):
        return None
    if state=="opposing_contact" and not (a and b):
        return None
    retention=mapping(row.get("retention"))
    holding=retention.get("state")
    effect={"object":target,"side":side,"thumb_contact":a,"index_contact":b,"opposition":state,
            "retention":"unverified"}
    if holding=="lifted_with_fingers_only":
        others=retention.get("other_contacts")
        lift,pair,drift=(retention.get(k) for k in ("lift_m","pair_lift_m","drift_m"))
        # A maintained hold can be below the original height after lowering.
        if (state!="opposing_contact" or type(others) is not int or others!=0
                or measured(lift,-2,2) is None or measured(pair,-2,2) is None
                or measured(drift,0,.007) is None):
            return None
        effect.update(retention=holding,lift_m=round(lift,4))
    elif holding=="separated_and_fell":
        fall=retention.get("fall_m")
        # The native sensor latches the event; it need not describe current contact.
        if measured(fall,.012,3) is None:
            return None
        effect.update(retention=holding,fall_m=round(fall,4))
    elif holding in ("relative_slip","external_contact_while_held"):
        effect["retention"]=holding
    elif holding!="unverified":
        return None
    return effect
