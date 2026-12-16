"""Visual learning from witnessed features, never world-provided names or uses."""
import re

FORMS={"fixture_indicator_lit":("rectangular_case_with_indicator","lit"),
       "fixture_indicator_dark":("rectangular_case_with_indicator","dark")}


def optical_signature(data):
    """Only the geometry and color the simulation is able to expose."""
    if not isinstance(data,dict) or data.get("shape")!="rectangular":return None
    extent=data.get("extent_cm")
    if not isinstance(extent,list) or len(extent)!=3:return None
    if not all(type(x) is int and 1<=x<=500 for x in extent):return None
    color=data.get("color")
    if not isinstance(color,str) or not re.fullmatch(r"[a-fA-F0-9]{6}",color):return None
    return "rectangular:"+"x".join(map(str,extent)), "color:"+color.lower()


def descriptor_for(item):
    form=item.get("visible_form")
    if isinstance(form,str) and form in FORMS:return FORMS[form]
    return optical_signature(item.get("optics"))


class SurfaceAppraisal:
    """Evidence → internal interest, not a goal chooser.

    Event appraisal precedes decision, as in FAtiMA's separation of
    emotional appraisal and deliberation (Mascarenhas et al., 2022).
    Independently implemented here; existing AKARI curiosity scale and
    wakefulness/comfort modulation are reused. No name or affordance is learned.
    """
    def __init__(self, db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS original_surface_appraisal(
                room TEXT NOT NULL, target TEXT NOT NULL, inspected INTEGER NOT NULL,
                PRIMARY KEY(room,target))""")

    @staticmethod
    def visible(scene):
        if scene.get("place")!="akari-bedroom-v01":
            return set()
        return {o["id"] for o in scene.get("visible",[]) if o.get("kind")=="surface"
                and o.get("visibility")=="visible" and isinstance(o.get("id"),str)
                and re.fullmatch(r"surface-[1-9][0-9]{0,3}",o["id"])}

    def look(self, scene, runtime):
        targets=sorted(self.visible(scene))
        if not targets or runtime.action in ("sleep","drowsy"):
            return []
        room=scene["place"]
        known=dict(self.db.execute("SELECT target,inspected FROM original_surface_appraisal WHERE room=?",
                                   (room,)))
        fresh=[t for t in targets if t not in known]
        if fresh:
            with self.db:
                self.db.executemany("INSERT OR IGNORE INTO original_surface_appraisal VALUES (?,?,0)",
                                    [(room,t) for t in fresh])
            # A cluster of newly seen faces is a single perceptual episode.
            # Reuse the existing unexamined-object stimulus, not a per-frame bonus.
            energy=max(.18,1.-runtime.sleepiness)*(.70+.30*runtime.comfort)
            runtime.curiosity=min(1.,runtime.curiosity+.10*energy)
            runtime.attention=min(1.,runtime.attention+.085*energy)
        return [{"target":t,"appraisal":("newly_noticed" if t in fresh
                                         else "previously_examined" if known.get(t)==1
                                         else "seen_before_not_examined")}
                for t in targets]

    def confirm(self, scene, command, effect, intervention):
        target=command.get("object")
        if (intervention!="none_reported" or command.get("choice_source")!="brain_ghost"
                or command.get("step")!=scene.get("step")
                or "kim_request" in (command.get("intent_handoff") or {})
                or not effect or effect.get("intended")!="see_target"
                or effect.get("state")!="achieved" or effect.get("target")!=target
                or target not in self.visible(scene)):
            return False
        with self.db:
            return self.db.execute("""UPDATE original_surface_appraisal SET inspected=1
                WHERE room=? AND target=? AND inspected=0""",(scene["place"],target)).rowcount==1


class ObjectAttunement:
    def __init__(self,db):
        self.db=db
        self.seen={}
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS observed_object_features(
                shape TEXT, feature TEXT, PRIMARY KEY(shape,feature))""")

    def read(self,scene):
        candidates=[]
        current={}
        for item in scene["visible"]:
            descriptor=descriptor_for(item)
            if descriptor is None or item.get("kind")!="item":continue
            shape,feature=descriptor
            key=(scene["place"],item["id"])
            current[key]=feature
            learned=[r[0] for r in self.db.execute(
                "SELECT feature FROM observed_object_features WHERE shape=? ORDER BY feature",(shape,))]
            label=("unexpected_feature" if learned and feature not in learned else
                   "familiar_feature" if learned else "unexamined")
            fresh=self.seen.get(key)!=feature
            candidates.append({"target":item["id"],"shape":shape,"feature":feature,
                "previously_verified":learned,"recognition":label,"fresh":fresh})
        return candidates,current

    def look(self,scene,runtime):
        if runtime.action in ("sleep","drowsy"):return []
        notices,self.seen=self.read(scene)
        gain={"unexamined":(.10,.085,.09),"unexpected_feature":(.13,.13,.17),
              "familiar_feature":(-.035,.01,0.)}
        energy=max(.18,1.-runtime.sleepiness)*(.70+.30*runtime.comfort)
        for note in notices:
            interest,attention,bias=gain[note["recognition"]]
            fresh=note["fresh"]
            if fresh:
                runtime.curiosity=max(0.,min(1.,runtime.curiosity+interest*energy))
                runtime.attention=max(0.,min(1.,runtime.attention+attention*energy))
            note["interest_bias"]=bias*energy if fresh else 0.
        return notices

    def remember(self,scene,intent,body):
        if (intent.get("intent")!="inspect" or body.get("world_status")!="observed"
            or body.get("constraints_ok") is not True or body.get("id")!=intent.get("id")
            or body.get("object")!=intent.get("object")
            or body.get("step")!=intent.get("step")):return False
        item=next((x for x in scene["visible"] if x["id"]==intent["object"] and x.get("kind")=="item"),None)
        descriptor=descriptor_for(item) if item else None
        if descriptor is None:return False
        shape,_=descriptor
        if shape=="rectangular_case_with_indicator":
            feature=body.get("observed_indicator")
            if feature not in ("lit","dark"):return False
        else:
            receipt=optical_signature(body.get("inspected_optics"))
            if receipt is None or receipt[0]!=shape:return False
            _,feature=receipt
        with self.db:
            row=self.db.execute("INSERT OR IGNORE INTO observed_object_features VALUES (?,?)",(shape,feature))
        return bool(row.rowcount)
