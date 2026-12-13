"""A locally requested readout of verified Brain evidence, not a new inference."""
import hashlib
import hmac
import json
import secrets
import time

from nerva.workdesk import WorkDesk, read_source

def digest(s):
    return hashlib.sha256(s.encode()).hexdigest()

def evidence(folder, job):
    desk = WorkDesk(folder)
    try:
        row = desk.db.execute("SELECT root,status FROM work_job WHERE id=?", (job,)).fetchone()
        if not row or row["status"] != "done":
            return None, "not_ready"
        sources = list(desk.db.execute("SELECT name,hash,excerpts FROM work_source WHERE job=? ORDER BY seq", (job,)))
    finally:
        desk.close()
    for src in sources:
        try:
            current, _ = read_source(row["root"], src["name"])
        except (OSError, ValueError, UnicodeError):
            return None, "source_changed"
        if not src["hash"] or not hmac.compare_digest(current, src["hash"]):
            return None, "source_changed"
    # Speak one short excerpt with its provenance; never trim or rewrite the quoted line.
    for src in sources:
        for line, quote in json.loads(src["excerpts"]):
            statement = f"確認した箇所を一つ読みます。{src['name']}、{line}行目。{quote}"
            if len(statement) <= 145 and statement.isprintable() and "[[" not in statement:
                return [{"statement":statement,"source":f"{src['name']}:{line}"}], "ready"
    return None, "no_short_excerpt"


def new_request(inbox, job):
    row = inbox.read(job)
    if row.get("work_state") != "done" or row.get("kind") == "compare":
        raise ValueError("完了済みの受付番号を指定してください")
    rid = secrets.token_hex(12)
    with inbox.db:
        inbox.db.execute("INSERT INTO speech_outbox VALUES (?,?,?,'queued')",(rid,job,time.time()))
    return rid


def claim(inbox):
    now = time.time()
    with inbox.db:
        inbox.db.execute("BEGIN IMMEDIATE")
        inbox.db.execute("UPDATE speech_outbox SET state='expired' WHERE state='queued' AND created < ?",(now-120,))
        row=inbox.db.execute("SELECT id,job FROM speech_outbox WHERE state='queued' ORDER BY created,id LIMIT 1").fetchone()
        if row:
            inbox.db.execute("UPDATE speech_outbox SET state='started' WHERE id=?",(row["id"],))
    return dict(row) if row else None


def clear_interrupted(inbox):
    with inbox.db:
        inbox.db.execute("UPDATE speech_outbox SET state='interrupted' WHERE state='started'")


def finish(inbox, rid, state):
    with inbox.db:
        inbox.db.execute("UPDATE speech_outbox SET state=? WHERE id=? AND state='started'",(state,rid))


def speech_packet(rid, facts, style):
    return {"id":rid,"canonical_facts":json.dumps(facts,ensure_ascii=False,sort_keys=True,separators=(",",":")),
            "tone":style["tone"],"gesture":style["gesture"]}


def prepare_next(inbox, ipc, style, media_factory=None):
    if not (item:=claim(inbox)):
        return None
    rid=item["id"]
    facts,state=evidence(inbox.folder,item["job"])
    if facts is None:
        finish(inbox,rid,state)
        return None
    packet=speech_packet(rid,facts,style)
    from nerva.speech_local import prepare
    media=(media_factory or prepare)(ipc,[packet])
    expected=digest(facts[0]["statement"])
    if media.get("state") == "ready" and media.get("text_sha256") != expected:
        media={"state":"text_only"}
    return rid,packet,media,expected


def observed(out, packet, text_digest, media):
    receipts=out.get("fact_receipts",[])
    if not any(x.get("request_id")==packet["id"] and
               x.get("observed_sha256")==digest(packet["canonical_facts"]) and
               x.get("tone")==packet["tone"] and x.get("gesture")==packet["gesture"] for x in receipts):
        return "unverified"
    if media.get("state") != "ready":
        return "text_only"
    playback=out.get("speech_playback",{})
    if playback.get("state")!="completed" or playback.get("text_sha256")!=text_digest:
        return "audio_unverified"
    peaks, end = playback.get("peak_weights",[]), playback.get("end_weights",[])
    if len(peaks) != 5 or len(end) != 5 or not any(w>.02 for w in peaks) or any(abs(w)>.02 for w in end):
        return "mouth_unverified"
    return "played"
