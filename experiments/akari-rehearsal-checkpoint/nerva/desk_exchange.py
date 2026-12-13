"""Translate Brain's proposal into the existing permission-checked desk contract."""


def decode(packet):
    if type(packet) is not dict or set(packet)!={"utterance","operation"}:
        raise ValueError("invalid exchange")
    message,action=packet["utterance"],packet["operation"]
    if (type(message) is not dict or set(message)!={"kind","text"}
            or message["kind"] not in ("reply","ask","silent")
            or not isinstance(message["text"],str)
            or (message["kind"]=="silent" and message["text"].strip())):
        raise ValueError("invalid utterance")
    # An utterance is never parsed as a command. A typed operation has to pass
    # the main desk's original file grants, explicit draft consent and checks.
    if action is None:
        return {"op":"ask" if message["kind"]=="ask" else "answer",
                "file":0,"field":"","reply":message["text"]}
    if (type(action) is not dict or set(action)!={"kind","file","field","content"}
            or action["kind"] not in ("find","check","compare","draft")
            or type(action["file"]) is not int or not isinstance(action["field"],str)
            or not isinstance(action["content"],str)):
        raise ValueError("invalid operation proposal")
    # Don't publish language alongside an unexecuted proposal or conflate
    # its words with an already observed outcome.
    if action["kind"]!="draft" and action["content"].strip():
        raise ValueError("read operation carries unverified content")
    return {"op":action["kind"],"file":action["file"],
            "field":action["field"],"reply":action["content"]}
