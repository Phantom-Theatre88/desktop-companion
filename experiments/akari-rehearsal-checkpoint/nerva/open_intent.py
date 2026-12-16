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

@dataclass(frozen=True)
class OwnIntent:
    purpose: str | None
    method: str | None
    valid: bool = True

    def receipt(self, state):
        out={"purpose":self.purpose,"method":self.method,"state":state}
        if state in _REASONS:
            out["limitation"]=_REASONS[state]
        return out


_REASONS={
    "effect_unspecified": "No concrete intended physical or sensory change was specified. No action was attempted.",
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
        "If the last attempt was not executed, consider that body's reply when deciding again."
    )
    keys=("place","visible","heart","recalled_observations","prior_room_changes",
          "object_recognition","view_history","previous_body","own_body_sense","estimated_support")
    evidence={k:packet[k] for k in keys if k in packet}
    prompt=("<start_of_turn>user\\n"+instruction+"\\n"+
            json.dumps(evidence,ensure_ascii=False,allow_nan=False)+
            "<end_of_turn>\\n<start_of_turn>model\\n")
    try:
        r=engine.request("/completion",{"prompt":prompt,"grammar":GRAMMAR,
            "n_predict":155,"temperature":.3,"cache_prompt":True},timeout=30)
        return _decode(json.loads(r["content"]))
    except (ValueError,TypeError,KeyError):
        return OwnIntent(None,None,False)


def bind(intent, visible, body_ready):
    """Only encode equivalent full phrases. Compound/unknown methods stay unbound.

    These are existing device operations, not a list of choices for the Brain.
    In particular, 'sit to look at X' is not 'inspect X', and neither the
    closest observed object nor a new body destination may be selected here.
    """
    if not intent.valid:
        return None, "invalid_brain_intent"
    if intent.method is None:
        return None, "no_method_chosen"
    if intent.purpose is None:
        return None, "purpose_unspecified"
    m=intent.method.rstrip(".。")
    m=re.sub(r"^(?:I will |I would |To )","",m,flags=re.IGNORECASE)
    target=""
    body_part=None
    endpoint=None
    if re.fullmatch(r"(?:move|explore|act|investigate|observe|look|動く|探索する|観察する)",m,re.IGNORECASE):
        return None,"effect_unspecified"
    if re.fullmatch(r"(?:wait|pause|remain still|stay still|stay where I am)",m,re.IGNORECASE):
        action="wait"
    elif re.fullmatch(r"(?:attend to my own body|sense my body|feel how my body responds)",m,re.IGNORECASE):
        action="sense_body"
    elif match := re.fullmatch(r"(?i:sense movement in|feel movement in|sense) (?:my )?([a-zA-Z]{2,40})",m):
        body_part=match[1]
        action="sense_body"
    elif match := re.fullmatch(r"(?i:move) (?:my )?(left|right) (hand|toes) (?:slightly )?(forward|back|up|down)",m,re.IGNORECASE):
        side,part,direction=(v.lower() for v in match.groups())
        endpoint={"part":side+part.capitalize(),"direction":direction}
        action="body_effect"
    elif match := re.fullmatch(r"(?i:raise|lift) (?:my )?(left|right) (hand|toes)(?: slightly)?",m,re.IGNORECASE):
        side,part=(v.lower() for v in match.groups())
        endpoint={"part":side+part.capitalize(),"direction":"up"}
        action="body_effect"
    elif re.fullmatch(r"(?:change (?:my )?viewpoint|look from a different position|move to get a different view)",m,re.IGNORECASE):
        action="change_view"
    elif match := re.fullmatch(r"(?i:inspect|look at|observe) ([\w-]{1,100})",m):
        target=match[1]
        if not any(item.get("id")==target and item.get("visibility")=="visible" for item in visible):
            return None,"target_not_observed"
        action="inspect"
    else:
        return None,"method_not_supported"
    if action in {"sense_body","change_view"} and not body_ready:
        return None,"body_not_available"
    decision={"intent":action,"object":target,"purpose":intent.purpose}
    if body_part is not None:decision["body_sense_part"]=body_part
    if endpoint is not None:decision["endpoint_effect"]=endpoint
    return decision,"dispatched"
