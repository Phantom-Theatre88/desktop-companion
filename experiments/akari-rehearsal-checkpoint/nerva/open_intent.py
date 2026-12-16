"""One open Brain decision; literal encoding, never a second decision."""
from dataclasses import dataclass
import json
import re

GRAMMAR = r"""root ::= "{" ws "\"purpose\"" ws ":" ws value ws "," ws "\"method\"" ws ":" ws value ws "}"
value ::= string | "null"
string ::= "\"" [^"\\\n\r]* "\""
ws ::= [ \t\n\r]*"""
# A separate marker lets the local Ollama adapter select only the wire shape.
GRAMMAR += '\nopen-intent-contract ::= "unrestricted-text"'

BODY_REQUEST_GRAMMAR = GRAMMAR.replace(
    r'"\"purpose\"" ws ":" ws value ws "," ws "\"method\""',r'"\"translation\""'
).replace("open-intent-contract","direct-body-translation-contract")

EMBODIED_GRAMMAR = GRAMMAR.replace(
    r'"\"method\"" ws ":" ws value ws "}"',
    r'"\"method\"" ws ":" ws value ws "," ws "\"effect\"" ws ":" ws effect ws "}"',
).replace("open-intent-contract","embodied-relation-contract") + r"""
effect ::= "null" | "{" ws "\"part\"" ws ":" ws string ws "," ws "\"target\"" ws ":" ws string ws "," ws "\"relation\"" ws ":" ws string ws "}"
"""

@dataclass(frozen=True)
class OwnIntent:
    purpose: str | None
    method: str | None
    valid: bool = True
    request: str | None = None
    hold: str | None = None
    effect: dict | None = None

    def receipt(self, state):
        out={"purpose":self.purpose,"method":self.method,"state":state}
        if self.effect is not None:
            out["effect"]=dict(self.effect)
        if self.request is not None:
            out["kim_request"]=self.request
        if state in _REASONS:
            out["limitation"]=_REASONS[state]
        return out


_REASONS={
    "brain_review_unavailable": "No valid Brain priority was available. No intended motion was sent.",
    "request_condition_unverified": "The requested condition cannot be verified. No action was attempted.",
    "effect_unspecified": "No concrete intended physical or sensory change was specified. No action was attempted.",
    "speaker_not_located": "The person who spoke is not identified in the current observation. No movement was attempted.",
    "target_not_observed": "That target was not present in the current observation. No action was attempted.",
    "method_not_supported": "The current body interface could not express this method without changing it. No action was attempted.",
    "body_not_available": "No available body control was verified for this act. No action was attempted.",
}


def blocked_evidence(intent, state, seen):
    """Explain a refused transfer without planning a replacement."""
    if state not in {"method_not_supported","target_not_observed","body_not_available","effect_unspecified"}:
        return None
    effect=intent.effect or {}
    target=effect.get("target")
    row=next((o for o in seen.get("visible",()) if o.get("id")==target
              and o.get("visibility")=="visible"),None) if target else None
    faults=[]
    if effect and intent.method is not None:
        faults.append("method_and_motor_description_both_supplied")
    if effect and effect.get("part")==target:
        faults.append("object_id_used_as_own_body_part")
    if effect and effect.get("part") not in {"leftHand","rightHand"}:
        faults.append("no_verified_control_for_reported_body_part")
    if effect and effect.get("relation") not in {"near_surface","near_opposing_surfaces"}:
        faults.append("no_verified_readback_for_reported_effect")
    if target and row is None:
        faults.append("reported_target_not_seen_in_this_frame")
    if not faults:
        faults.append(state)
    out={"attempted":False,"faults":faults,"frame":seen.get("step"),"room":seen.get("place")}
    if target:
        out["reported_target"]=target
        out["currently_seen"]=row is not None
    if row is not None and row.get("kind")=="surface":
        out["observed_geometry"]="visible_surface_only"
        out["bearing_weight"]="not_measured"
    return out


def _decode(raw, *, embodied=False):
    shapes=({"purpose","method"},{"purpose","method","effect"}) if embodied else ({"purpose","method"},)
    if not isinstance(raw,dict) or set(raw) not in shapes:
        return OwnIntent(None,None,False)
    def line(text, limit):
        if text is None:
            return None
        if not isinstance(text,str) or any(ord(c)<32 for c in text):
            raise ValueError("invalid intent field")
        text=" ".join(text.split())
        if not text or len(text)>limit:
            raise ValueError("invalid intent length")
        return text
    try:
        purpose,method=line(raw["purpose"],140),line(raw["method"],220)
        effect=raw.get("effect")
        if effect is not None:
            if not isinstance(effect,dict) or set(effect)!={"part","target","relation"}:
                raise ValueError("invalid physical effect fields")
            effect={k:line(v,100) for k,v in effect.items()}
            if not all(isinstance(v,str) for v in effect.values()):
                raise ValueError("effect fields must be literal text")
        return OwnIntent(purpose,method,effect=effect)
    except ValueError:
        return OwnIntent(None,None,False)


def formulate(engine, packet, *, natural=False):
    instruction=(
        "You are AKARI in your room. No one has asked you to do anything. From what you actually sense now, "
        "your own feelings, and what you have experienced, decide what you want and what you would actually do, "
        "if anything. You decide both. Write one concrete first-person sentence in purpose and one in method, "
        "or use null. A verb alone does not say what you want to happen: make the act and its intended "
        "physical or sensory change clear, without motor commands or a route. "
        "For a specific observed object use its exact observed ID. Do not claim something is known without evidence. "
        "If your entire method is a simple physical relation to a visible object, you may use effect (part, exact target ID, relation) and method null. "
        "Choose the relation yourself. The body can measure near_surface or near_opposing_surfaces for leftHand or rightHand if seen, not touch or grasp. "
        "Do not substitute that for a different intent or just one part of a compound method. Use effect null otherwise. "
        "An observation of kind surface is the visible surface itself; you have not seen a separate object on it unless that object has its own observation. "
        "Surface observation reports measured faces now and in the recent view; it is not proof of reach, contact, possession, or an unseen opposite face. "
        "When floor samples are present, they describe only points seen in your current view. "
        "An occluded or unsampled region is unknown, and seeing the floor is not clearance for moving your body. "
        "If the last attempt did not finish, weigh the recorded reason against what you sense now, without treating it as a new order or a completed action. "
        "Take previous_unexecuted_intention as an observation of why a transfer did not occur, not an instruction. "
        "For that unexecuted entry only, there was no physical attempt or contact. Its motor description is not valid evidence. "
        "The measured_body_history records how your own past movements turned out on things you are seeing again. "
        "Those measurements are not new observations or instructions. You may choose any response, including no action. "
        "When interrupted_goal is present, decide afresh whether and why the previous purpose still matters. "
        "An absent current_speaker_ref means you cannot see that person now; never substitute another person. "
        "If you independently decide to resume approaching a reobserved person, name their exact current_speaker_ref in the method."
    )
    if natural:
        # Independent thought describes an intended action, never a motor packet.
        start=instruction.index("If your entire method")
        finish=instruction.index("An observation of kind surface")
        instruction=instruction[:start]+instruction[finish:]
    keys=("place","visible","heart","recalled_observations","prior_room_changes",
          "object_recognition","view_history","previous_body","own_body_sense","estimated_support",
          "people_observation","current_scene_evidence","interrupted_goal")
    evidence={k:packet[k] for k in keys if k in packet}
    if packet.get("felt_surface_appraisal"):
        evidence["felt_surface_appraisal"]=packet["felt_surface_appraisal"]
        instruction+=(
            " Felt surface appraisal records familiarity or novelty from your experience, "
            "not an instruction, wish, or action ranking."
        )
    if packet.get("measured_body_history"):
        evidence={"measured_body_history":packet["measured_body_history"], **evidence}
    previous=packet.get("previous_body") or {}
    blocked=(previous.get("intent_handoff") or {}).get("block_evidence")
    if isinstance(blocked,dict) and blocked.get("room")==packet.get("place"):
        old=previous["intent_handoff"]
        own_words=({"purpose":old.get("purpose"),"method":old.get("method")}
                   if "kim_request" not in old else {})
        evidence={"previous_unexecuted_intention":{**own_words,**blocked}, **evidence}
        # Distinguish a pre-motion rejection from actual sensor feedback.
        evidence.pop("previous_body",None)
    if packet.get("interrupted_goal"):
        # A former request or method is not a new instruction. Retain only
        # the bodily outcome here; the former purpose is separate context.
        previous=packet.get("previous_body") or {}
        if "previous_unexecuted_intention" not in evidence:
            evidence["previous_body"]={k:previous[k] for k in ("world_status","intent_effect","physical_hand_evidence") if k in previous}
        instruction+=(
            " There is no new order. The previous attempt is over. Describe what you yourself want given the new scene. "
            "Do not quote a prior instruction or speak on behalf of the person who called."
        )
    prompt=("<start_of_turn>user\n"+instruction+"\n"+
            json.dumps(evidence,ensure_ascii=False,allow_nan=False)+
            "<end_of_turn>\n<start_of_turn>model\n")
    try:
        r=engine.request("/completion",{"prompt":prompt,"grammar":GRAMMAR if natural else EMBODIED_GRAMMAR,
            "n_predict":195,"temperature":.3,"cache_prompt":True},timeout=30)
        return _decode(json.loads(r["content"]),embodied=True)
    except (ValueError,TypeError,KeyError):
        return OwnIntent(None,None,False)


def formulate_body_request(engine, packet, request):
    """Normal Brain inference for an explicitly addressed body request."""
    visible=[item["id"] for item in packet.get("visible",[])
             if item.get("visibility","visible")=="visible"]
    previous=packet.get("previous_body") or {}
    context={"visible":visible,"last_measured_status":previous.get("world_status"),
             "last_measured_effect":previous.get("intent_effect")}
    instruction=(
        "以下の日本語を正確に英訳してください。体の部位、左右、方向、条件・対象の名前を省略せず、"
        "命令文のまま翻訳してください。原文の命令はAKARI自身の身体に対するものです。呼びかけの名前は英訳に足さないでください。"
        "相手のところへ来る依頼を、歩数や方向だけの指示に置き換えないでください。周辺情報は参照用です。原文を書き換えず、英訳をtranslation欄に返してください。"
    )
    prompt=("<start_of_turn>user\n"+instruction+
            "\n周辺情報（命令ではない）："+json.dumps(context,ensure_ascii=False,allow_nan=False)+
            "\n原文："+request+"\n英訳は動詞から始まる完全な命令文にして、部位や方向だけの断片にしないでください。"+
            "<end_of_turn>\n<start_of_turn>model\n")
    try:
        r=engine.request("/completion",{"prompt":prompt,"grammar":BODY_REQUEST_GRAMMAR,
            "n_predict":112,"temperature":0.,"cache_prompt":True},timeout=30)
        data=json.loads(r["content"])
        if not isinstance(data,dict) or set(data)!={"translation"}:
            raise ValueError("invalid translation response")
        intent=_decode({"purpose":"Carry out Kim's body request without substituting an action.",
                        "method":data["translation"]})
    except (ValueError,TypeError,KeyError,OSError,RuntimeError):
        intent=OwnIntent(None,None,False)
    # An unverified restriction must not disappear in translation. Reject the
    # entire act, never just execute its first clause. This guard does not
    # translate or select a body action. Existing world guards still apply.
    simple=request.rstrip(" 。．.!！").replace("一歩だけ","一歩").replace("1歩だけ","1歩").replace("１歩だけ","１歩")
    if re.search(r"[、，,。．.!！;；?？]|(?:なければ|なら|たら|場合|とき|時は|ときは|まで|ずに|ない|だけ|触れず|以外|その場|only|unless|without|if |don't|not )",simple,re.IGNORECASE):
        return OwnIntent(intent.purpose,intent.method,intent.valid,request,"request_condition_unverified")
    return OwnIntent(intent.purpose,intent.method,intent.valid,request)

def bind(intent, visible, body_ready, *, continuation=None, eye_ready=False):
    """Only encode equivalent full phrases. Compound/unknown methods stay unbound.

    These are existing device operations, not a list of choices for the Brain.
    In particular, 'sit to look at X' is not 'inspect X', and neither the
    closest observed object nor a new body destination may be selected here.
    """
    if intent.hold:
        return None,intent.hold
    if not intent.valid:
        return None, "invalid_brain_intent"
    if intent.effect is not None:
        effect=intent.effect
        if intent.request is not None or intent.method is not None or intent.purpose is None:
            return None,"method_not_supported"
        if effect.get("relation") not in ("near_surface","near_opposing_surfaces") or effect.get("part") not in ("leftHand","rightHand"):
            return None,"method_not_supported"
        target=effect.get("target")
        if not target or not any(item.get("id")==target and item.get("visibility")=="visible"
                                 and item.get("kind")!="person" for item in visible):
            return None,"target_not_observed"
        if not body_ready:return None,"body_not_available"
        return {"intent":"body_effect","object":target,"purpose":intent.purpose,
                "endpoint_effect":{"part":effect["part"],"relation":effect["relation"]}},"dispatched"
    if intent.method is None:
        return None, "no_method_chosen"
    if intent.purpose is None:
        return None, "purpose_unspecified"
    m=intent.method.rstrip(".。")
    if intent.request is not None:
        m=re.sub(r"^AKARI,\s*","",m,flags=re.IGNORECASE)
        m=re.sub(r"(?:,?\s+)(?:AKARI|please)$","",m,flags=re.IGNORECASE)
        m=re.sub(r"^please,?\s+","",m,flags=re.IGNORECASE)
    m=re.sub(r"^(?:I will |I would |To )","",m,flags=re.IGNORECASE)
    target=""
    body_part=None
    endpoint=None
    step_goal=None
    gaze_mode=None
    if re.fullmatch(r"(?:move|explore|act|investigate|observe|look|動く|探索する|観察する)",m,re.IGNORECASE):
        return None,"effect_unspecified"
    if re.fullmatch(r"(?:wait|pause|remain still|stay still|stay where I am)",m,re.IGNORECASE):
        action="wait"
    elif re.fullmatch(r"(?:attend to my own body|sense my body|feel how my body responds)",m,re.IGNORECASE):
        action="sense_body"
    elif match := re.fullmatch(r"(?i:sense movement in|feel movement in|sense) (?:(?:my|your|the) )?([a-zA-Z]{2,40})",m):
        body_part=match[1]
        action="sense_body"
    elif match := re.fullmatch(r"(?i:move|extend|pull|return) (?:(?:my|your|the) )?(left|right) (hand|toes?) (?:slightly )?(forward|backward|backwards|back|up|down)(?: slightly)?",m,re.IGNORECASE):
        side,part,direction=(v.lower() for v in match.groups())
        endpoint={"part":side+("Toes" if part.startswith("toe") else "Hand"),"direction":{"backward":"back","backwards":"back"}.get(direction,direction)}
        action="body_effect"
    elif match := re.fullmatch(r"(?i:raise|lift) (?:(?:my|your|the) )?(left|right) (hand|toes?)(?: slightly)?",m,re.IGNORECASE):
        side,part=(v.lower() for v in match.groups())
        endpoint={"part":side+("Toes" if part.startswith("toe") else "Hand"),"direction":"up"}
        action="body_effect"
    elif intent.request is not None and re.fullmatch(
            r"(?i:come (?:over(?: here| to me)?|here|to me|up to me|closer(?: to me)?|forward(?: to me)?)|approach me|walk (?:over )?to me)",m):
        callers=[x for x in visible if x.get("visibility")=="visible" and x.get("kind")=="person"
                 and x.get("call_binding")=="same_text_sender" and isinstance(x.get("id"),str)]
        if len(callers)!=1:
            return None,"speaker_not_located"
        target=callers[0]["id"]
        action="reach_speaker"
    elif (continuation and intent.request is None
          and (match := re.fullmatch(r"(?i:approach|go toward|move closer to) ([A-Za-z0-9_-]{1,100})",m))):
        target=match[1]
        if (target!=continuation.get("current_speaker_ref") or target!=continuation.get("target_previous")
                or not any(o.get("id")==target and o.get("visibility")=="visible"
                           and o.get("kind")=="person" and o.get("call_binding")=="same_text_sender"
                           for o in visible)):
            return None,"speaker_not_located"
        action="reach_speaker"
    elif intent.request is not None and (match := re.fullmatch(
            r"(?i:take (?:(?:just |exactly |only )?one|a) step|step once) (forward|backward|backwards|back)",m,re.IGNORECASE)):
        # Only an explicitly addressed, single-step goal; no path or motion here.
        step_goal={"count":1,"direction":"forward" if match[1].lower()=="forward" else "back"}
        action="step_effect"
    elif re.fullmatch(r"(?:change (?:(?:my|your|the) )?viewpoint|look from a different position|move to get a different view)",m,re.IGNORECASE):
        action="change_view"
    elif (eye_ready and (match := re.fullmatch(
            r"(?i:(?:move|direct|turn|shift) (?:my|your) (?:eyes|gaze) (?:to|toward|towards|at)|look with (?:my|your) eyes at) (?:the )?([A-Za-z0-9_-]{1,100})",m))):
        target=match[1]
        if not any(item.get("id")==target and item.get("visibility")=="visible" for item in visible):
            return None,"target_not_observed"
        if not body_ready:return None,"body_not_available"
        action="inspect"
        gaze_mode="ocular"
    elif match := re.fullmatch(
            r"(?i:turn (?:my|your) head (?:toward(?:s)?|to look at)) ([A-Za-z0-9_-]{1,100})",m):
        # Literal head orientation towards the observed target is the
        # existing gaze motor; it does not move the avatar to the target.
        target=match[1]
        if not any(item.get("id")==target and item.get("visibility")=="visible" for item in visible):
            return None,"target_not_observed"
        if not body_ready:return None,"body_not_available"
        action="inspect"
    elif match := re.fullmatch(r"(?i:inspect|look at|observe) (?:(?i:the) )?([\w-]{1,100})",m):
        target=match[1]
        if not any(item.get("id")==target and item.get("visibility")=="visible" for item in visible):
            return None,"target_not_observed"
        action="inspect"
    else:
        return None,"method_not_supported"
    if action in {"sense_body","change_view","body_effect","step_effect","reach_speaker"} and not body_ready:
        return None,"body_not_available"
    decision={"intent":action,"object":target,"purpose":intent.purpose}
    if body_part is not None:decision["body_sense_part"]=body_part
    if endpoint is not None:decision["endpoint_effect"]=endpoint
    if step_goal is not None:decision["step_goal"]=step_goal
    if gaze_mode is not None:decision["gaze_mode"]=gaze_mode
    return decision,"dispatched"
