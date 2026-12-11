"""Observe a person without claiming to know their motives. Experimental rehearsal policy."""
import json
from ghost_core import SemanticEvent

class SocialReview:
    def __init__(self,ghost):
        self.ghost=ghost
        self.db=ghost.memory.db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS interpersonal_review(
          episode TEXT PRIMARY KEY REFERENCES episodes(event_id), clear_witnesses INTEGER NOT NULL,
          last_witness_ms INTEGER NOT NULL, updated_ms INTEGER);
        """)
    def latest(self,actor,room):
        return self.db.execute("""
          SELECT e.event_id,e.occurred_ms,r.clear_witnesses,r.last_witness_ms,r.updated_ms
          FROM episodes e LEFT JOIN interpersonal_review r ON e.event_id=r.episode
          WHERE e.actor_id=? AND e.situation=? AND e.kind='witnessed_interruption'
          ORDER BY e.occurred_ms DESC,e.event_id DESC LIMIT 1""",(actor,room)).fetchone()

    def estimate(self,actor,room,at):
        row=self.latest(actor,room)
        if row is None or row['occurred_ms']>at:return 'none'
        if row['updated_ms'] is not None and row['updated_ms']<=at:return 'circumstantial'
        return 'unresolved'

    def witness(self, *, actor, room, at, uid, body_status, evidence, after):
        # Only the matching, visible and verified body result makes this a Witness.
        # There is no route for external text, mind-reading, or affecting an unseen identity.
        if not actor or body_status not in ('observed','occluded','acknowledged') or evidence.get('visible') is not True:return
        effect=evidence.get('effect')
        if effect=='shared_space_interrupted' and body_status=='occluded':
            e=SemanticEvent(uid+'-person','witnessed_interruption',at,actor)
            self.ghost.record(e,after,situation=room,outcome='unknown',important=True,
                              facts=json.dumps({'effect':effect,'actor':actor},ensure_ascii=False),
                              initial_guess='同じ場所にいた相手との動線が重なった。遮った理由も相手の意図も不明。')
            return
        if effect!='shared_space_remained_clear' or body_status not in ('observed','acknowledged'):return
        prior=self.latest(actor,room)
        if not prior or at<=prior['occurred_ms'] or prior['updated_ms'] is not None:return
        last=prior['last_witness_ms'] or prior['occurred_ms']
        if at-last<1500:return
        n=(prior['clear_witnesses'] or 0)+1
        with self.db:
            self.db.execute("""INSERT OR REPLACE INTO interpersonal_review VALUES(?,?,?,?)""",
                            (prior['event_id'],n,at,at if n>=2 else None))
            if n>=2:
                self.db.execute("INSERT INTO interpretations(event_id,at_ms,text) VALUES(?,?,?)",
                   (prior['event_id'],at,'後の観察では同じ相手と二度、安全に動線を共有できた。遮蔽は状況次第だった可能性がある。相手の意図は今も不明。'))
