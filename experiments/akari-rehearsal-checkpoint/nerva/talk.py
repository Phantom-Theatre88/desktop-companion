"""Local text act crossing Ghost → NERVA → Character. No TTS."""
from hashlib import sha256
from math import isfinite

MAX_TEXT = 16_000


def pack(intent):
    text = intent["text"]
    if (not isinstance(text, str) or not text.strip() or len(text) > MAX_TEXT
            or any(not c.isprintable() and c not in "\n\t" for c in text)):
        raise ValueError("Characterで安全に表示できないテキストです")
    expression = intent["expression"]
    if any(type(expression[k]) not in (int, float) or not isfinite(expression[k])
           or not 0 <= expression[k] <= 1 for k in ("openness", "attention")):
        raise ValueError("invalid Ghost expression")
    return {"id": intent["id"], "mode": "text", "text": text,
            "expression": {k: expression[k] for k in ("openness", "attention")}}


def shown(command, result):
    expected=command["character_talk"]
    outcome=result.get("character_talk")
    return (isinstance(outcome,dict) and result.get("id")==command["id"]
            and result.get("step")==command["step"] and result.get("constraints_ok") is True
            and outcome.get("id")==expected["id"] and outcome.get("visible") is True
            and outcome.get("text_sha256")==sha256(expected["text"].encode("utf-8")).hexdigest())
