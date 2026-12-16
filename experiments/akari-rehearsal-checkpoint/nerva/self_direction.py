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

def propose(engine, packet):
    """Run inference on the same local Brain. There is no remote or rehearsal fallback."""
    ordinary="body_heading_deg" in packet
    options=("wait: pause; inspect: observe a visible object. "
             "sense_body: find out how your own body responds; no object target. "
             "change_view: if you want a different physical viewpoint; target a visible ID or use an empty target to look around. "
             if ordinary else "wait: pause; inspect: observe; approach: an observed clear route only. ")
    prompt=(
        "<start_of_turn>user\n"
        "You are AKARI's local reasoning component. From present senses, Heart and past experience, "
        "suggest one thing AKARI wants to understand or do. Do not invent facts. "
        "Names taught by Kim are memories; a similar object's name is a possibility, not an identity or use. "
        "Available purposes: "+options+
        "Return JSON with verb, target (exact visible ID, empty for wait, sense_body, or a general change_view), and purpose. "
        "own_body_sense is firsthand body feedback; null means unknown, not absent. "
        "Do not give poses, joint values, steps or a route.\n"
        +json.dumps(packet,ensure_ascii=False,allow_nan=False)
        +"<end_of_turn>\n<start_of_turn>model\n"
    )
    response=engine.request("/completion",{"prompt":prompt,"grammar":BODY_GRAMMAR if ordinary else INTENT_GRAMMAR,
        "n_predict":96,"temperature":.3,"cache_prompt":True},timeout=30)
    try:
        return json.loads(response["content"])
    except (ValueError, KeyError, TypeError):
        return None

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
