"""Current sensory evidence. No goal, direction decision, or motor action."""
from math import hypot,isfinite

FLOOR_STATES={"visible_floor","occluded","outside_view","unobserved"}

def real(x,low,high):
    return type(x) in (float,int) and isfinite(x) and low<=x<=high

def snapshot(seen, raw):
    """Keep unknowns, never equate seeing floor with a safe route."""
    raw=raw if isinstance(raw,dict) else {}
    cells=[]
    for s in raw.get("cells",[])[:24] if isinstance(raw.get("cells"),list) else []:
        if not isinstance(s,dict) or s.get("state") not in FLOOR_STATES:continue
        a,d=s.get("bearing_deg"),s.get("range_m")
        if not real(a,-180,180) or not real(d,.08,5):continue
        cell={"bearing_deg":round(a),"range_m":round(d,2),"state":s["state"]}
        if s["state"]=="occluded" and real(s.get("occluder_m"),.01,6):
            cell["occluder_m"]=round(s["occluder_m"],2)
        cells.append(cell)
    entities=[]
    for entity in seen.get("visible",[])[:18]:
        if not isinstance(entity,dict):continue
        r=entity.get("relative_m")
        if (not isinstance(entity.get("id"),str) or not isinstance(r,list)
                or len(r)!=3 or not all(real(x,-10,10) for x in r)):
            continue
        row={"id":entity["id"],"kind":entity.get("kind","unknown"),"range_m":round(hypot(r[0],r[2]),2),
             "relative_m":r,"known_identity":entity.get("identity") if entity.get("meaning_unknown") is False else None}
        if entity.get("call_binding")=="same_text_sender" and row["kind"]=="person":
            row["source_of_request"]=True
        if isinstance(entity.get("optics"),dict):
            row["observed_features"]=entity["optics"]
        entities.append(row)
    # Measured geometric contact is not pressure, balance, or a permission to move.
    support=seen.get("whole_support",{}).get("floor_proxy",{})
    if not isinstance(support,dict):support={}
    return {"place":seen["place"],"scene_step":seen["step"],"visible_entities":entities,
            "sampled_floor":cells,
            "supported_feet":[s for s in ("left","right") if isinstance(support.get(s),dict)
                              and support[s].get("near_support") is True],
            "perception_limits":{"floor_is_not_route_clearance":True,"unsampled_space":"unknown",
                                 "unseen_people":"unknown","force_or_pressure":None}}


# Only receipt fields are structured. Brain chooses what is relevant from the
# real frame. No action, bearing goal or set of movements is proposed here.
SCENE_GRAMMAR='root ::= "{" ws "\\"visible\\"" ws ":" ws choice ws "," ws "\\"unknown\\"" ws ":" ws choice ws "}"\nchoice ::= "null" | "\\"" [a-zA-Z_0-9]+ "\\""\nws ::= [ \\t\\n\\r]*\nscene-awareness-contract ::= "evidence-references"\n'

def scene_facts(survey):
    facts={}
    for i,e in enumerate(survey["visible_entities"]):
        facts[f"V{i+1}"]={"observed":True,"space":e["kind"],"entity_id":e["id"],
                           "distance_m":e["range_m"],"local_x_m":e["relative_m"][0],
                           "speaker_relation":e.get("source_of_request",False)}
    # Summarize samples by certainty, not by an inferred path or destination.
    # Keep every underlying bearing and range in the returned evidence.
    for state,key in (("visible_floor","floor_seen"),("occluded","blocked_view"),
                      ("outside_view","outside_view"),("unobserved","unmeasured")):
        samples=[c for c in survey["sampled_floor"] if c["state"]==state]
        if samples:
            facts[key]={"observed":state in {"visible_floor","occluded"},
                        "space":state,"samples":samples}
    return facts


def read_scene(engine,survey):
    import json
    facts=scene_facts(survey)
    cards={key:((v["space"], v["distance_m"],v["local_x_m"]) if key.startswith("V")
                else (v["space"],len(v["samples"]))) for key,v in facts.items()}
    visible=[key for key in facts if key.startswith("V") or key=="floor_seen"]
    uncertain=[key for key in facts if key in {"blocked_view","outside_view","unmeasured"}]
    prompt=(
        "You are AKARI. These cards describe what you can see now. V cards show an entity kind, "
        "distance and relative X in metres. Other cards show visibility of floor samples. "
        "Which visible entity or floor detail matters most to understand the room right now? "
        "Which region is still unknown? Answer with the exact card keys, or null if no card applies. "
        "Visible floor is not proof of a clear route. Do not choose an action. "
        'Return one key in "visible" and one in "unknown".\n'+json.dumps(cards))
    try:
        result=engine.request("/completion",{"prompt":"<start_of_turn>user\n"+prompt+
            "<end_of_turn>\n<start_of_turn>model\n","grammar":SCENE_GRAMMAR,"n_predict":75,
            "scene_refs":{"visible":visible,"unknown":uncertain},"temperature":0.},timeout=20)
        obj=json.loads(result["content"])
    except (ValueError,TypeError,KeyError,OSError,RuntimeError,AttributeError):
        return {"state":"unconfirmed","reason":"scene_reading_unavailable"}
    if not isinstance(obj,dict) or set(obj)!={"visible","unknown"}:
        return {"state":"unconfirmed","reason":"scene_reading_invalid"}
    for key,choices in (("visible",visible),("unknown",uncertain)):
        if obj[key] is not None and (not isinstance(obj[key],str) or obj[key] not in choices):
            return {"state":"unconfirmed","reason":"scene_evidence_invalid"}
    identified={obj["visible"]:facts[obj["visible"]]} if obj["visible"] else {}
    unknown={obj["unknown"]:facts[obj["unknown"]]} if obj["unknown"] else {}
    return {"state":"grounded_reading" if identified and unknown else "incomplete_reading",
            "cited_seen":identified,"cited_unknown":unknown}


class SceneTracks:
    """Short-lived observations for Brain. Not a source of live destinations."""
    def __init__(self):
        self.place=None
        self.frame=-1
        self.last={}

    def update(self, seen):
        place, frame = seen.get("place"), seen.get("step")
        if not isinstance(place,str) or type(frame) is not int:
            return {"current":[],"last_seen_only":[]}
        if self.place!=place or frame<self.frame:
            self.place=place
            self.last.clear()
        self.frame=frame
        current=[]
        ids=set()
        for o in seen.get("visible",[])[:18]:
            if not isinstance(o,dict):continue
            handle=o.get("id")
            if (not isinstance(handle,str) or o.get("visibility","visible")!="visible"
                    or not handle or len(handle)>96 or handle in ids):
                continue
            ids.add(handle)
            xyz=o.get("relative_m")
            xyz=list(xyz) if isinstance(xyz,list) and len(xyz)==3 and all(real(x,-30,30) for x in xyz) else None
            kind=o.get("kind","unknown")
            if kind not in ("person","item","unknown"):kind="unknown"
            prior=self.last.get(handle)
            row={"id":handle,"kind":kind,"currently_visible":True,
                 "current_relative_m":xyz,"observed_at_frame":frame}
            if prior and prior["observed_at_frame"]<frame-1:
                row["same_scene_handle_seen_before"]=True
            if kind=="person":current.append(row)
            self.last[handle]=row
        previous=[]
        for handle,row in list(self.last.items()):
            count=frame-row["observed_at_frame"]
            if count>8:
                del self.last[handle]
            elif handle not in ids and count>0 and row["kind"]=="person":
                previous.append({"id":handle,"kind":row["kind"],"currently_visible":False,
                                 "current_relative_m":None,
                                 "last_seen_at_frame":row["observed_at_frame"],
                                 "relative_m_at_previous_observation_not_current":row["current_relative_m"]})
        if len(self.last)>64:
            self.last=dict(sorted(self.last.items(),key=lambda x:x[1]["observed_at_frame"])[-64:])
        return {"current":current,"last_seen_only":previous[:8]}
