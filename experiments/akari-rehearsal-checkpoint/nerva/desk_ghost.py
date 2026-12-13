"""Meaningful local desk interactions for the existing Ghost, not model-invented feelings."""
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
        g.growth.learn_outcome(stamp,outcome)
        g.checkpoint(at_ms=stamp)
        return True

    def init(self):
        with self.ghost.memory.db as db:
            db.execute("CREATE TABLE IF NOT EXISTS desk_feedback(event_id TEXT PRIMARY KEY,outcome TEXT NOT NULL)")
