"""Transfer evidence about visible object forms, never identity or intent."""
class Transfer:
    FORMS=frozenset(('signal_panel','paper_surface','elbow_switch','lamphousing','container'))
    def __init__(self,db):
        self.db=db
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS transfer_evidence (
          form TEXT NOT NULL, room TEXT NOT NULL, successes INTEGER NOT NULL,
          failures INTEGER NOT NULL, at_ms INTEGER NOT NULL, PRIMARY KEY(form,room)
        );
        """)
    def record(self,form,room,at,outcome):
        if not isinstance(form,str) or form not in self.FORMS or outcome not in ('completed_observation','occluded'):return
        with self.db:
            self.db.execute("""INSERT INTO transfer_evidence VALUES(?,?,?,?,?)
                ON CONFLICT(form,room) DO UPDATE SET
                  successes=min(12,successes+excluded.successes),failures=min(12,failures+excluded.failures),
                  at_ms=excluded.at_ms WHERE excluded.at_ms>=transfer_evidence.at_ms""",
                (form,room,int(outcome=='completed_observation'),int(outcome=='occluded'),at))
    def preference(self,form,place,at):
        if not isinstance(form,str) or form not in self.FORMS:return 0.
        room_results=[]
        for r in self.db.execute("""SELECT * FROM transfer_evidence
                                   WHERE form=? AND room<>? AND at_ms<=?""",(form,place,at)):
            n=r['successes']+r['failures']
            if n<1:continue
            room_results.append(((r['successes']-r['failures'])/n,min(1.,n/2.)))
        if len(room_results)<2:return 0.
        # Across independently seen contexts, withhold prior when evidence disagrees.
        if min(r[0] for r in room_results)<0<max(r[0] for r in room_results):return 0.
        return .12*sum(value*confidence for value,confidence in room_results)/len(room_results)
