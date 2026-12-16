"""Keep AKARI's observed outcomes, affect and Brain hypotheses separate."""
import json
import math

METRICS=("terminated_early","wall_contacts","median_slip_m","median_forward_m",
         "median_sim_time_s","median_velocity_m_s","goal_met")

def finite(value):
    return type(value) in (int,float) and math.isfinite(value)

def decide_promotion(before,candidate,goal,*,interrupted=False):
    """Compare identical held-out starts; this is not a gait or success answer."""
    if interrupted:return "interrupted"
    for key in METRICS[:-1]:
        if not finite(before.get(key)) or not finite(candidate.get(key)):
            return "unverified"
    n0,n1=before.get("naturalness_mean"),candidate.get("naturalness_mean")
    if n0 is not None or n1 is not None:
        if not all(finite(x) for x in (n0,n1)) or n1<.70 or n1<n0-.025:
            return "naturalness_not_established"
    for key in ("terminated_early","wall_contacts"):
        if candidate[key]>before[key]:return "safety_regression"
    if candidate["median_slip_m"] > before["median_slip_m"] + .015:
        return "slip_regression"
    error=lambda x:abs(x["median_velocity_m_s"]-goal)
    if error(candidate)>error(before)+.05:return "tracking_regression"
    if candidate["goal_met"] and not before["goal_met"]: return "adopted"
    if any(candidate[k]<before[k] for k in ("terminated_early","wall_contacts")):
        return "adopted"
    if (error(before)-error(candidate)>.035 and
            candidate["median_sim_time_s"]>=before["median_sim_time_s"] and
            candidate["median_slip_m"]<=before["median_slip_m"] and not candidate["terminated_early"]):
        return "adopted"
    if (n1 is not None and candidate["goal_met"] and before["goal_met"]
        and finite(before.get("efficiency_mean")) and finite(candidate.get("efficiency_mean"))
        and candidate["efficiency_mean"]-before["efficiency_mean"]>.025):
        return "adopted"
    return "no_verified_improvement"

def observed_context(senses):
    rays=senses.get("forward_distance_samples_m",[])
    if not rays or not all(finite(r) and r>=0 for r in rays):return "unobserved"
    return "near_visible_surface" if min(rays)<1.5 else "no_near_surface_in_rays"

class TrialMemory:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS akari_trial_lessons(
                id TEXT PRIMARY KEY, body TEXT NOT NULL, context TEXT NOT NULL,
                valid INTEGER NOT NULL, note TEXT NOT NULL)""")

    def remember(self,receipt,heart,reflection):
        result=receipt["evidence"]
        actual=result.get("candidate_after") or result.get("after") or {}
        if not result.get("attempted"):return
        context=observed_context(receipt["senses_before"])
        valid=result.get("policy_trial_schema")==1 and actual and not result.get("viewer_closed")
        valid=bool(valid and all(finite(actual.get(k)) for k in METRICS[:-1]))
        facts={k:actual[k] for k in METRICS if valid and k in actual}
        note={"id":receipt["id"],"facts":facts,
              "outcome":("goal_met" if actual.get("goal_met") else "goal_not_met") if valid else "unverified_or_interrupted",
              "felt_before":dict(heart),"prior_brain_hypothesis":reflection,
              "purpose":receipt.get("purpose"),"goal":receipt.get("goal_velocity_x"),
              "motor_candidate_decision":result.get("policy_promotion")}
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO akari_trial_lessons VALUES (?,?,?,?,?)",
                            (receipt["id"],receipt["body"],context,int(valid),
                             json.dumps(note,ensure_ascii=False,allow_nan=False)))

    def recall(self,body,senses):
        context=observed_context(senses)
        if context=="unobserved":return None
        rows=self.db.execute("""SELECT note FROM akari_trial_lessons
                 WHERE body=? AND context=? AND valid=1 ORDER BY rowid DESC LIMIT 12""",
                 (body,context))
        matched=[json.loads(row[0]) for row in rows]
        if not matched:return None
        failures=[r for r in matched if r["outcome"]=="goal_not_met"]
        adverse=[r for r in matched if r["facts"]["terminated_early"] or r["facts"]["wall_contacts"]]
        # Learned alertness in this body/context, not a motor command or a changed global mood.
        watchfulness=round((sum(1 for r in adverse)+1)/(len(matched)+2),3)
        return {"context":context,"experiences":len(matched),"unsuccessful":len(failures),
                "learned_watchfulness":watchfulness,"latest":matched[0],
                "latest_failure":failures[0] if failures else None}

REFLECTION_GRAMMAR=r'''root ::= "{" ws "\"hypothesis\"" ws ":" ws str ws "," ws "\"evidence_key\"" ws ":" ws str ws "," ws "\"test\"" ws ":" ws str ws "}"
str ::= "\"" [^"\\\n\r]* "\""
ws ::= [ \t\n\r]*
physical-trial-reflection-contract ::= "valid"'''

def reconsider(brain,senses,recall):
    if not recall or not recall["latest_failure"]:return None
    last=recall["latest_failure"]
    data={"past_failure":{k:last[k] for k in ("id","facts","purpose","goal")},
          "now":senses,"ghost_learned_watchfulness":recall["learned_watchfulness"]}
    prompt=("This is a past failure, not a prediction. Explain why the body may have failed. "
            "First choose a named numerical measure from past_failure.facts as evidence_key. "
            "In hypothesis, cite that measured result using the real number and explain what it suggests. "
            "If it cannot tell you the cause, explicitly say why the cause is unknown. "
            "In test, describe one different observation or condition that would distinguish causes. "
            "Do not give a promise of success or repeat the previous purpose. "
            "Return hypothesis, evidence_key and test. Data: "+
            json.dumps(data,ensure_ascii=False,allow_nan=False))
    raw=brain.request("/completion",{"prompt":"<start_of_turn>user\n"+prompt+
        "<end_of_turn>\n<start_of_turn>model\n","grammar":REFLECTION_GRAMMAR,
        "temperature":.25,"n_predict":115},timeout=40)
    value=json.loads(raw["content"])
    if (not isinstance(value,dict) or set(value)!={"hypothesis","evidence_key","test"} or
        not all(isinstance(s,str) and 0<len(s.strip())<=250 and s.isprintable() for s in value.values())):
        raise ValueError("Brain reflection could not be verified")
    key=value["evidence_key"]
    measured=last["facts"].get(key)
    if not finite(measured) or not number_in_text(measured,value["hypothesis"]):
        raise ValueError("Brain hypothesis is not grounded in its failed observation")
    return {"from_failure_id":last["id"],"measured_value":measured,**value}

def number_in_text(value,utterance):
    import re
    return any(abs(float(x)-float(value)) <= .0001 for x in
               re.findall(r"(?<![0-9.])-?(?:[0-9]+(?:\.[0-9]+)?|\.[0-9]+)(?![0-9.])",utterance))
