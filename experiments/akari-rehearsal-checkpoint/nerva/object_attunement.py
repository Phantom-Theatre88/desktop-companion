"""Visual learning from witnessed features, never world-provided names or uses."""
FORMS={"fixture_indicator_lit":("rectangular_case_with_indicator","lit"),
       "fixture_indicator_dark":("rectangular_case_with_indicator","dark")}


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
            descriptor=FORMS.get(item.get("visible_form"))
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
            or body.get("object")!=intent.get("object")):return False
        item=next((x for x in scene["visible"] if x["id"]==intent["object"] and x.get("kind")=="item"),None)
        descriptor=FORMS.get(item.get("visible_form")) if item else None
        feature=body.get("observed_indicator")
        if descriptor is None or feature not in ("lit","dark"):return False
        with self.db:
            row=self.db.execute("INSERT OR IGNORE INTO observed_object_features VALUES (?,?)",(descriptor[0],feature))
        return bool(row.rowcount)
