"""AKARI's local Brain formulates a purpose; Ghost has the final say."""
import json
from dataclasses import dataclass

MOTOR_VERBS = frozenset({"wait", "inspect", "approach", "sense_body", "change_view"})
UNAVAILABLE = frozenset({"occluded", "not_aligned", "path_interrupted", "body_unavailable", "not_reached"})
INTENT_GRAMMAR = r'''root ::= "{" ws "\"verb\"" ws ":" ws string ws "," ws "\"target\"" ws ":" ws string ws "," ws "\"purpose\"" ws ":" ws string ws "}"
string ::= "\"" [^"\\\n\r]* "\""
ws ::= [ \t\n\r]*'''

BODY_GRAMMAR = INTENT_GRAMMAR + '\nbody-boundary ::= "ordinary"'

@dataclass(frozen=True)
class Purpose:
    verb: str
    target: str
    purpose: str

def observation_gap(packet):
    """Only return a mismatch backed by a verified look in the current view."""
    visible={x["id"] for x in packet.get("visible", [])}
    return [{"object":v["object"],
             "last_method":"observe_from_current_position",
             "measured_result":"no_new_visual_evidence",
             "still_unresolved":v.get("previous_unresolved")}
            for v in packet.get("view_history", [])
            if v["object"] in visible and v.get("status")=="no_new_visual_evidence"
            and v.get("looks_from_same_view",0)>=2 and v.get("previous_unresolved")]

def propose(engine, packet):
    """Run inference on the same local Brain. There is no remote or rehearsal fallback."""
    ordinary="body_heading_deg" in packet
    options=("wait: pause; inspect: observe a visible object. "
             "sense_body: find out how your own body responds; no object target. "
             "change_view: if you want a different physical viewpoint; target a visible ID or use an empty target to look around. "
             if ordinary else "wait: pause; inspect: observe; approach: an observed clear route only. ")
    frame=dict(packet)
    gap=observation_gap(packet) if ordinary else []
    if gap:
        frame["observed_mismatch"]=gap
    changed=packet.get("motion_observation")
    live_note=(
        "You are reviewing an active intent, not starting a separate task. Use only the new live evidence for the present scene. "
        "A past target position is not its current location. Decide whether the original purpose is still justified now. "
        "Distinguish suspending it from inspecting a different currently observed target. Do not invent a reachable path. "
        if isinstance(changed,dict) else "")
    prompt=(
        "<start_of_turn>user\n"
        "You are AKARI's local reasoning component. From present senses, Heart and past experience, "
        "suggest one thing AKARI wants to understand or do. Do not invent facts. "
        "Names taught by Kim are memories; a similar object's name is a possibility, not an identity or use. "
        + ("Brain makes the decision using Ghost's present feelings and interests as input, not as facts or commands. "
           "A failed way of looking is not evidence that interest ended. "
           "Distinguish a question worth checking from the way it was last checked; decide whether any further "
           "evidence is worth seeking. A deliberate pause is valid. Do not assume unseen objects or an open path. "
           "Purpose should state the concrete thing to clarify, or the reason to stop, not merely repeat the verb. "
           if ordinary else "")+
        +live_note+"Available purposes: "+options+
        "Return JSON with verb, target (exact visible ID, empty for wait, sense_body, or a general change_view), and purpose. "
        "own_body_sense is firsthand body feedback; null means unknown, not absent. "
        "Do not give poses, joint values, steps or a route.\n"
        +json.dumps(frame,ensure_ascii=False,allow_nan=False)
        +"<end_of_turn>\n<start_of_turn>model\n"
    )
    def infer(text):
        response=engine.request("/completion",{"prompt":text,"grammar":BODY_GRAMMAR if ordinary else INTENT_GRAMMAR,
            "n_predict":140 if ordinary else 96,"temperature":.3,"cache_prompt":True},timeout=30)
        try:
            return json.loads(response["content"])
        except (ValueError, KeyError, TypeError):
            return None
    proposal=infer(prompt)
    if not isinstance(proposal,dict) or proposal.get("verb")!="inspect" or not gap:
        return proposal
    if not any(proposal.get("target")==v["object"] for v in gap):
        return proposal
    # Give Brain one chance to reconcile a contradiction with sensory evidence.
    # No action is selected here, and the first proposal was not executed.
    suffix="<end_of_turn>\n<start_of_turn>model\n"
    reconsider=("\nThe proposed method for this observation was already tried without new evidence. "
                "Use observed_mismatch and current Heart to make a fresh decision. The earlier proposal was not executed. "
                "Do not invent evidence or an instruction to move. Either continuing or stopping is your decision.\n"
                + json.dumps({"unexecuted_proposal":proposal},ensure_ascii=False))
    revised=infer(prompt.removesuffix(suffix)+reconsider+suffix)
    return revised if isinstance(revised,dict) else proposal


def validate(raw, visible, previous, *, mobility=False):
    if not isinstance(raw,dict) or set(raw)!={"verb","target","purpose"}:
        return None,"invalid_proposal"
    verb,target,purpose=(raw[k] for k in ("verb","target","purpose"))
    if not all(isinstance(v,str) for v in (verb,target,purpose)) or verb not in MOTOR_VERBS:
        return None,"invalid_proposal"
    purpose=" ".join(purpose.split())
    if not purpose or len(purpose)>140 or len(target)>100:
        return None,"invalid_proposal"
    if (mobility and verb=="approach") or (not mobility and verb in {"sense_body","change_view"}):
        return None,"unsupported_body_purpose"
    if verb in {"wait","sense_body"}:
        return (Purpose(verb,target,purpose),"") if not target else (None,"invented_target")
    if verb=="change_view" and not target:
        return Purpose(verb,target,purpose),""
    evidence=next((o for o in visible if o.get("id")==target and o.get("visibility")=="visible"),None)
    if evidence is None:
        return None, "not_seen"
    if verb=="approach" and evidence.get("route_observed")!="clear":
        return None, "route_unverified"
    last=previous or {}
    if (verb=="approach" and last.get("world_status") in UNAVAILABLE
        and last.get("object")==target and last.get("verb")==verb):
        return None, "last_attempt_failed_without_new_route_evidence"
    return Purpose(verb,target,purpose),""
