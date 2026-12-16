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

@dataclass(frozen=True)
class OwnIntent:
    purpose: str | None
    method: str | None
    valid: bool = True
    request: str | None = None
    hold: str | None = None

    def receipt(self, state):
        out={"purpose":self.purpose,"method":self.method,"state":state}
        if self.request is not None:
            out["kim_request"]=self.request
        if state in _REASONS:
            out["limitation"]=_REASONS[state]
        return out


_REASONS={
    "request_condition_unverified": "The requested condition cannot be verified. No action was attempted.",
    "effect_unspecified": "No concrete intended physical or sensory change was specified. No action was attempted.",
    "speaker_not_located": "The person who spoke is not identified in the current observation. No movement was attempted.",
    "target_not_observed": "That target was not present in the current observation. No action was attempted.",
    "method_not_supported": "The current body interface could not express this method without changing it. No action was attempted.",
    "body_not_available": "No available body control was verified for this act. No action was attempted.",
}


def _decode(raw):
    if not isinstance(raw,dict) or set(raw)!={"purpose","method"}:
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
        return OwnIntent(line(raw["purpose"],140),line(raw["method"],220))
    except ValueError:
        return OwnIntent(None,None,False)


def formulate(engine, packet):
    instruction=(
        "You are AKARI in your room. No one has asked you to do anything. From what you actually sense now, "
        "your own feelings, and what you have experienced, decide what you want and what you would actually do, "
        "if anything. You decide both. Write one concrete first-person sentence in purpose and one in method, "
        "or use null. A verb alone does not say what you want to happen: make the act and its intended "
        "physical or sensory change clear, without motor commands or a route. "
        "For a specific observed object use its exact observed ID. Do not claim something is known without evidence. "
        "If the last attempt did not finish, distinguish the prior physical result from what you sense now. "
        "When interrupted_goal is present, decide afresh whether and why the previous purpose still matters. "
        "An absent current_speaker_ref means you cannot see that person now; never substitute another person. "
        "If you independently decide to resume approaching a reobserved person, name their exact current_speaker_ref in the method."
    )
    keys=("place","visible","heart","recalled_observations","prior_room_changes",
          "object_recognition","view_history","previous_body","own_body_sense","estimated_support",
          "people_observation","current_scene_evidence","interrupted_goal")
    evidence={k:packet[k] for k in keys if k in packet}
    if packet.get("interrupted_goal"):
        # A former request or method is not a new instruction. Retain only
        # the bodily outcome here; the former purpose is separate context.
        previous=packet.get("previous_body") or {}
        evidence["previous_body"]={k:previous[k] for k in ("world_status","intent_effect") if k in previous}
        instruction+=(
            " There is no new order. The previous attempt is over. Describe what you yourself want given the new scene. "
            "Do not quote a prior instruction or speak on behalf of the person who called."
        )
    prompt=("<start_of_turn>user\\n"+instruction+"\\n"+
            json.dumps(evidence,ensure_ascii=False,allow_nan=False)+
            "<end_of_turn>\\n<start_of_turn>model\\n")
    try:
        r=engine.request("/completion",{"prompt":prompt,"grammar":GRAMMAR,
            "n_predict":155,"temperature":.3,"cache_prompt":True},timeout=30)
        return _decode(json.loads(r["content"]))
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

def bind(intent, visible, body_ready, *, continuation=None):
    """Only encode equivalent full phrases. Compound/unknown methods stay unbound.

    These are existing device operations, not a list of choices for the Brain.
    In particular, 'sit to look at X' is not 'inspect X', and neither the
    closest observed object nor a new body destination may be selected here.
    """
    if intent.hold:
        return None,intent.hold
    if not intent.valid:
        return None, "invalid_brain_intent"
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
    return decision,"dispatched"
