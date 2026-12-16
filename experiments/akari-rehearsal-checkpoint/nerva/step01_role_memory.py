"""Role-specific experiential learning on shared, verified trial consequences."""
import hashlib
import json
import math

ROLES=("brain","ghost","nerva")

def signed_effect(value):
    if value is None:return None
    if type(value) not in (float,int) or not math.isfinite(value) or not 0<=value<=1:
        raise ValueError("effect must be unknown or in [0,1]")
    return float(value)

class Experience:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS step01_experience(
                role TEXT, id TEXT, context TEXT, choice TEXT, outcome TEXT,
                PRIMARY KEY(role,id))""")

    def learn(self,*,role,id,context,choice,task,natural,efficient,source):
        """Do not turn an unverified event or a guessed score into a success."""
        if role not in ROLES:raise ValueError("unknown role")
        if source not in {"observed","synthetic_test"}:return False
        if not all(isinstance(s,str) and 0<len(s)<=220 for s in (id,context,choice)):
            raise ValueError("missing trace link")
        for v in (task,natural,efficient):signed_effect(v)
        if task is None:return False
        # Unknown remains distinct from unnatural. An efficiency number in an
        # unsuccessful or inappropriate trial never teaches that it was better.
        qualified=task>=.75 and natural is not None and natural>=.70
        row={"task":task,"natural":natural,"efficiency":efficient if qualified else None,"source":source}
        with self.db:
            cur=self.db.execute("INSERT OR IGNORE INTO step01_experience VALUES (?,?,?,?,?)",
                           (role,id,context,choice,json.dumps(row,allow_nan=False)))
        return bool(cur.rowcount)

    def estimate(self,role,context,*,source="observed"):
        """Update beliefs from successes and failures in the particular situation."""
        if role not in ROLES:raise ValueError("unknown role")
        results={}
        for choice,raw in self.db.execute("""SELECT choice,outcome FROM step01_experience
                                      WHERE role=? AND context=? ORDER BY rowid DESC LIMIT 120""",(role,context)):
            d=json.loads(raw)
            if d["source"]==source:results.setdefault(choice,[]).append(d)
        def mean(rows,key):
            v=[x[key] for x in rows if x[key] is not None]
            return sum(v)/len(v) if v else None
        return {k:{"n":len(v),"task":mean(v,"task"),"natural":mean(v,"natural"),
                   "efficiency":mean(v,"efficiency")} for k,v in results.items()}

    def brain_evidence(self,context):
        return self.estimate("brain",context)

    def ghost_focus(self,context):
        # This changes what attracts Ghost's attention, not the external action.
        return {k:{"learned_confidence":round(v["task"]*(v["n"]/(v["n"]+2)),4),
                   "unexplained":v["natural"] is None,"seen":v["n"]}
                for k,v in self.estimate("ghost",context).items()}
