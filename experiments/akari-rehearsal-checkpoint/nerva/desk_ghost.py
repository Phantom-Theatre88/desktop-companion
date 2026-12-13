"""Meaningful local desk interactions for the existing Ghost, not model-invented feelings."""
from ghost_auto import clamp01
from brain_boundary import expression_style
from ghost_clock import wall_ms
from ghost_core import SemanticEvent

# Identity comes from the private local desk boundary, never claim text.
ACTOR="local-desk-operator"
KIND="desk_response_feedback"
SITUATION="local_collaboration"

class DeskGhost:
    def __init__(self, ghost):
        self.ghost=ghost

    def clock(self):
        g=self.ghost
        seen=g.memory.db.execute("SELECT MAX(at_ms) FROM accepted").fetchone()[0] or 0
        now=max(wall_ms(), g._event_wall, seen)
        g.runtime.recovery_mood=g.growth.baseline(now)
        g.advance(now-g._event_wall)
        g._event_wall=now
        return now

    def context(self, event_id):
        g=self.ghost
        stamp=self.clock()
        event=SemanticEvent(event_id,KIND,stamp,ACTOR)
        decision=g.choose(event,SITUATION)
        support=decision["evidence"] or {}
        style=expression_style(g.heart.snapshot())
        if decision["intent"]=="observe_before_engaging":
            style={**style,"tone":"gentle","gesture":"consider"}
        return {"stance":decision["intent"],"tone":style["tone"],
                "explicit_feedback_count":support.get("count",0)},style

    # Local desk calibration, not a new personality LOCK. The poll only
    # advances observation time; it does not itself generate a wish to speak.
    def initiative(self, *, partner_seen_at, earliest):
        now=self.clock()
        rt=self.ghost.runtime
        if (partner_seen_at is None or now < earliest
                or not 20_000 <= now-partner_seen_at <= 180_000
                or rt.action in {"sleep","drowsy"} or rt.sleepiness >= .40):
            return None
        relationship=self.ghost.memory.trend(ACTOR,KIND,SITUATION,now)
        pos,neg=(relationship["positive"],relationship["adverse"]) if relationship else (0.,0.)
        experience=(pos-neg)/(pos+neg+3.)
        # Desire to interact is independent of affection. Relationship, current
        # comfort/attention and learned experience influence whether to act on it.
        threshold=.57-.045*(rt.affection-.55)-.065*experience
        if rt.social < threshold or rt.comfort < .40 or rt.attention < .37:
            return None
        style=expression_style(self.ghost.heart.snapshot())
        return {"reason":"want_to_connect","heart":{
            name:round(getattr(rt,name),3) for name in
            ("mood","comfort","social","affection","curiosity","boredom","sleepiness","attention")},
            "tone":style["tone"]}

    def contact(self):
        # One real text turn, not a fabricated voice/touch or a work event.
        now=self.clock()
        rt=self.ghost.runtime
        # Small stimulus and refractory period prevent a burst of input from
        # manufacturing an extreme mood or instant attachment.
        db=self.ghost.memory.db
        last=db.execute("SELECT stamp FROM desk_social_clock WHERE id=1").fetchone()[0]
        if last is None or now-last>=30_000:
            rt.social=clamp01(rt.social+.082*rt.comfort+.026*rt.curiosity+.009*rt.mood)
            with db:
                db.execute("UPDATE desk_social_clock SET stamp=? WHERE id=1",(now,))
        return now

    def talk_intent(self, content, ident, *, origin):
        """Receive Brain's words unchanged and choose their delivery."""
        # The owner has already supplied the interaction; no made-up emotion
        # or facts in the utterance. Only delivery draws on the same Heart.
        g=self.ghost
        rt=g.runtime
        trace=g.memory.trend(None,"character_text","daily_desk",g._event_wall)
        caution=.80 if trace and trace["adverse"]>trace["positive"] else 1.
        return {"id":ident,"origin":origin,"text":content,"expression":{
            "openness":round(caution*(.18+.44*rt.comfort+.26*rt.mood),3),
            "attention":round(rt.attention,3)}}

    def talk_outcome(self, talk_id, shown):
        g=self.ghost
        now=self.clock()
        event=SemanticEvent(talk_id+"-result","character_text",now)
        g.record(event,g.heart.snapshot(),situation="daily_desk",
                 outcome="positive" if shown else "adverse",
                 facts="displayed" if shown else "display_unconfirmed")
        g.checkpoint(at_ms=now)
        return {"display":"shown" if shown else "unconfirmed"}

    def spoke(self, now):
        rt=self.ghost.runtime
        rt.social=clamp01(rt.social-.13)
        self.ghost.checkpoint(at_ms=now)

    def feedback(self, turn_id, accepted):
        g=self.ghost
        event_id="desk-feedback:"+turn_id
        if g.memory.db.execute("""SELECT 1 FROM desk_feedback WHERE event_id=?
             UNION ALL SELECT 1 FROM accepted WHERE event_id=?
             UNION ALL SELECT 1 FROM episodes WHERE event_id=?""",(event_id,event_id,event_id)).fetchone():
            return False
        stamp=self.clock()
        event=SemanticEvent(event_id,KIND,stamp,ACTOR)
        outcome="positive" if accepted else "adverse"
        # Do not feed task facts or operator wording to Heart. The only
        # observed evidence is that this response was accepted or corrected.
        # Reserve episodes for corrections; routine positive feedback is a trend.
        g.record(event,g.heart.snapshot(),situation=SITUATION,outcome=outcome,
                 important=not accepted,facts="operator_accepted" if accepted else "operator_corrected")
        with g.memory.db:
            g.memory.db.execute("INSERT INTO desk_feedback VALUES (?,?)",(event_id,outcome))
        g.runtime.social=clamp01(g.runtime.social+(.032 if accepted else -.09))
        g.growth.learn_outcome(stamp,outcome)
        g.checkpoint(at_ms=stamp)
        return True

    def init(self):
        with self.ghost.memory.db as db:
            db.execute("CREATE TABLE IF NOT EXISTS desk_feedback(event_id TEXT PRIMARY KEY,outcome TEXT NOT NULL)")
            db.execute("CREATE TABLE IF NOT EXISTS desk_social_clock(id INTEGER PRIMARY KEY CHECK(id=1),stamp INTEGER,last_spoke INTEGER)")
            db.execute("INSERT OR IGNORE INTO desk_social_clock(id) VALUES(1)")
