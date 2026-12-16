"""An index of verified bodily outcomes, separate from intentions."""
import math

OBSERVED = {"approach":{"approached","path_interrupted"}, "inspect":{"observed","occluded"},
            "acknowledge":{"acknowledged"}, "reposition":{"stepped","turned"}}

def label(value, cap=100):
    return value[:cap] if isinstance(value,str) else ""

class ExperienceIndex:
    def __init__(self, db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS independent_experience(
                intent_id TEXT PRIMARY KEY, room TEXT NOT NULL, object TEXT NOT NULL, form TEXT NOT NULL,
                verb TEXT NOT NULL, purpose TEXT NOT NULL, result TEXT NOT NULL, travel_m REAL,
                last_seen INTEGER NOT NULL)""")

    def remember(self, scene, intent, physical, at):
        verb=intent.get("intent")
        outcome=physical.get("world_status")
        if physical.get("constraints_ok") is not True or outcome not in OBSERVED.get(verb,set()):
            return  # No inference about the room from a broken motor or an unexecuted command.
        subject=next((o for o in scene["visible"] if o.get("id")==intent.get("object")),None)
        if not subject:return
        motion=physical.get("free_motion") if verb=="reposition" else physical.get("locomotion")
        travel=motion.get("distance" if verb=="reposition" else "distance_advanced_m") if isinstance(motion,dict) else None
        valid=type(travel) in (int,float) and math.isfinite(travel) and -.05<=travel<=1.
        room,target,form=label(scene["place"]),label(subject["id"]),label(subject.get("visible_form"))
        with self.db:
            self.db.execute("""DELETE FROM independent_experience
                WHERE room=? AND object=? AND verb=? AND result=?""",(room,target,verb,outcome))
            self.db.execute("INSERT INTO independent_experience VALUES (?,?,?,?,?,?,?,?,?)",
                (intent["id"],room,target,form,verb,label(intent.get("purpose"),140),outcome,
                 round(travel,3) if valid else None,at))
            self.db.execute("""DELETE FROM independent_experience WHERE intent_id IN
                (SELECT intent_id FROM independent_experience ORDER BY last_seen DESC,rowid DESC LIMIT -1 OFFSET 128)""")

    def relevant(self, scene):
        room=label(scene["place"])
        seen={label(o.get("id")):label(o.get("visible_form")) for o in scene["visible"]}
        rows=self.db.execute("""SELECT room,object,form,verb,purpose,result,travel_m
                               FROM independent_experience ORDER BY last_seen DESC,rowid DESC""")
        choices=[]
        for src,target,form,verb,purpose,result,travel in rows:
            for observed,shape in seen.items():
                if src==room and target==observed:match="same_object_here"
                elif form and form==shape:match="similar_observed_form"
                else:continue
                datum={"about":observed,"match":match,"prior_target":target,"verb":verb,"purpose":purpose,
                       "observed_result":result}
                if travel is not None:datum["measured_travel_m"]=travel
                choices.append(datum)
        choices.sort(key=lambda x:x["match"]!="same_object_here")
        return choices[:3]
