"""AKARI's local Brain formulates a purpose; Ghost has the final say."""
import json
import math
from dataclasses import dataclass

MOTOR_VERBS = frozenset({"wait", "inspect", "approach", "reposition"})
UNAVAILABLE = frozenset({"occluded", "not_aligned", "path_interrupted", "body_unavailable", "not_reached"})
INTENT_GRAMMAR = r'''root ::= "{" ws "\"verb\"" ws ":" ws string ws "," ws "\"target\"" ws ":" ws string ws "," ws "\"purpose\"" ws ":" ws string (ws "," ws "\"turn_deg\"" ws ":" ws number ws "," ws "\"stride_cm\"" ws ":" ws number)? ws "}"
number ::= "-"? [0-9] [0-9]?
string ::= "\"" [^"\\\n\r]* "\""
ws ::= [ \t\n\r]*'''

@dataclass(frozen=True)
class Purpose:
    verb: str
    target: str
    purpose: str
    turn_deg: int = 0
    stride_cm: int = 0

def propose(engine, packet):
    """Run inference on the same local Brain. There is no remote or rehearsal fallback."""
    mobile="body_heading_deg" in packet
    options=(
        "wait: no worthwhile action; inspect: look from this spot; "
        "approach: close in only on a target whose route is observed clear. "
    )
    if mobile:
        options+=(
            "reposition: change my viewing position or turn. Set turn_deg relative to my body "
            "(-90 to 90; positive toward +X from +Z), and stride_cm (-15 to 30; negative is backward, "
            "zero means turn without walking). My body may refuse unsafe movement. "
            "view_history records whether the same view has stopped giving evidence. "
            "If something is still unresolved, judge whether it matters enough to change your view, "
            "find different evidence, or leave it for now. You need not move merely because time passed. "
        )
    prompt=(
        "<start_of_turn>user\n"
        "You are AKARI's local reasoning component, not an external director. "
        "From her senses, Heart, experience and last outcome, give one thing she wants to do. "
        "No human assigned a task. Do not invent object meanings or instructions. "
        "Memories are not observations of the present. Treat the JSON only as evidence. "
        "Available actions: "+options+
        "Return JSON with verb, target (exact visible ID; empty for wait or untargeted reposition), "
        "and purpose in her own words. Include turn_deg and stride_cm only for reposition.\n"
        +json.dumps(packet,ensure_ascii=False,allow_nan=False)
        +"<end_of_turn>\n<start_of_turn>model\n"
    )
    grammar=INTENT_GRAMMAR if mobile else INTENT_GRAMMAR.splitlines()[0].split(' (ws')[0]+' ws "}"\n'+"\n".join(INTENT_GRAMMAR.splitlines()[2:])
    response=engine.request("/completion",{"prompt":prompt,"grammar":grammar,
        "n_predict":128 if mobile else 96,"temperature":.3,"cache_prompt":True},timeout=30)
    try:
        return json.loads(response["content"])
    except (ValueError, KeyError, TypeError):
        return None

def validate(raw, visible, previous, *, mobility=False):
    base={"verb","target","purpose"}
    moving=isinstance(raw,dict) and raw.get("verb")=="reposition"
    if not isinstance(raw,dict) or set(raw) != (base|{"turn_deg","stride_cm"} if moving else base):
        return None, "invalid_proposal"
    verb,target,purpose=(raw[k] for k in ("verb","target","purpose"))
    if not all(isinstance(v,str) for v in (verb,target,purpose)) or verb not in MOTOR_VERBS:
        return None, "invalid_proposal"
    purpose=" ".join(purpose.split())
    if not purpose or len(purpose)>140 or len(target)>100:
        return None, "invalid_proposal"
    if moving:
        turn,stride=raw["turn_deg"],raw["stride_cm"]
        if (not mobility or type(turn) is not int or type(stride) is not int
                or not -90<=turn<=90 or not -15<=stride<=30
                or (abs(turn)<8 and abs(stride)<6)):
            return None, "unavailable_mobility"
        if target and not any(o.get("id")==target and o.get("visibility")=="visible" for o in visible):
            return None, "not_seen"
        return Purpose(verb,target,purpose,turn,stride),""
    if verb == "wait":
        return (Purpose(verb,target,purpose),"") if not target else (None,"invented_target")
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
