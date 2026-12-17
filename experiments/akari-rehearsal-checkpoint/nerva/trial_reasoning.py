"""Active trial selection from Brain-generated hypotheses, not motion choices.

The capabilities here cover only a measurable physical target in this mode.
No hypothesis can authorize an actuator, change a guard, or claim a result.
"""
import json
import math
from .trial_error import finite

# Observation names and scales, not candidate actions or ground-truth causes.
METRICS={"terminated_early_fraction":1., "median_slip_m":1.0,
         "median_sim_time_s":6., "median_velocity_m_s":1.2}

def measures(result):
    a=result.get("candidate_after") or result.get("after") or {}
    if result.get("policy_trial_schema")!=1 or result.get("viewer_closed"):
        return None
    seeds=result.get("held_out_seeds") or []
    if not seeds or any(not finite(a.get(k)) for k in
       ("terminated_early","median_slip_m","median_sim_time_s","median_velocity_m_s")):
        return None
    return {**{k:a[k] for k in METRICS if k in a},
            "terminated_early_fraction":a["terminated_early"]/len(seeds)}

class HypothesisBook:
    def __init__(self,db):
        self.db=db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS akari_hypothesis_trials(
                       id TEXT PRIMARY KEY, context TEXT NOT NULL, result TEXT NOT NULL)""")

    def experience(self,context):
        rows=self.db.execute("""SELECT result FROM akari_hypothesis_trials
                    WHERE context=? ORDER BY rowid DESC LIMIT 16""",(context,))
        return [json.loads(row[0]) for row in rows]

    def settle(self,attempt_id,context,plan,result):
        actual=measures(result)
        if actual is None or not plan or abs(result["goal_velocity_x"]-plan["velocity_x"])>1e-9:
            return None
        observed=actual[plan["metric"]]
        losses={h["claim"]:round(abs(y-observed)/METRICS[plan["metric"]],5)
                for h,y in zip(plan["hypotheses"],plan["predictions"])}
        info=abs(list(losses.values())[0]-list(losses.values())[1])
        # A tie teaches no preference; the losing prediction is never erased.
        record={"id":attempt_id,"plan":plan,"observed":actual,"prediction_errors":losses,
                "information_gain":round(info,5),
                "outcome":("goal_met" if (result.get("candidate_after") or result["after"]).get("goal_met") else "goal_not_met"),
                "control_version":result.get("candidate_weight_sha256",result.get("active_weight_sha256")),
                "stance":"physical evidence, not a proven cause"}
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO akari_hypothesis_trials VALUES (?,?,?)",
                            (attempt_id,context,json.dumps(record,ensure_ascii=False,allow_nan=False)))
        return record

    def attention(self,context):
        history=self.experience(context)
        if not history:return {}
        levels={}
        for metric in METRICS:
            relevant=[h for h in history if h["plan"]["metric"]==metric]
            if relevant:
                signal=sum(h["information_gain"] for h in relevant)/len(relevant)
                surprise=sum(min(h["prediction_errors"].values()) for h in relevant)/len(relevant)
                levels[metric]={"trials":len(relevant),"how_much_we_learned":round(signal,4),
                                "still_unexplained":round(surprise,4)}
        return levels

def parse_plan(brain_reply, context_rows, previous_goal, interests, pick=None):
    hypotheses=brain_reply.get("hypotheses")
    if not isinstance(hypotheses,list) or len(hypotheses)!=2:
        raise ValueError("need two genuine competing explanations")
    if (not all(isinstance(h,str) and 3<=len(h.strip())<=180 and h.isprintable() for h in hypotheses)
        or hypotheses[0].casefold().strip()==hypotheses[1].casefold().strip()):
        raise ValueError("non-distinct hypotheses")
    tests=brain_reply.get("tests")
    if not isinstance(tests,list) or len(tests)<2 or len(tests)>4:
        raise ValueError("Brain did not generate alternative trials")
    ranked=[]
    for t in tests:
        if (not isinstance(t,dict) or set(t)!={"why","velocity_x","metric","predictions"}):
            continue
        v,metric,why,p=(t[k] for k in ("velocity_x","metric","why","predictions"))
        if (not finite(v) or not 0.<=v<=.85 or metric not in METRICS or
            not isinstance(why,str) or not why.strip() or why.strip()==metric or len(why)>220 or not why.isprintable() or
            not isinstance(p,list) or len(p)!=2 or not all(finite(x) for x in p)):
            continue
        if metric=="median_velocity_m_s":
            sane=all(-METRICS[metric]<=x<=METRICS[metric] for x in p)
        else:
            sane=all(0.<=x<=METRICS[metric] for x in p)
        if not sane:continue
        # Repeating an independently successful option is legitimate.
        if finite(previous_goal) and abs(v-previous_goal)<.015 and pick is None:continue
        n=sum(abs(v-r["plan"]["velocity_x"])<.025 and metric==r["plan"]["metric"] for r in context_rows)
        separation=abs(p[0]-p[1])/METRICS[metric]
        if separation<.025:continue
        attention=interests.get(metric,{}).get("still_unexplained",0.)
        ranked.append((separation/(1+n)+.2*min(1.,attention),{
           "velocity_x":round(float(v),3),"metric":metric,"predictions":p,"why":why,"information":separation,
           "hypotheses":[{"claim":h.strip()} for h in hypotheses]}))
    groups={m:[r for r in ranked if r[1]["metric"]==m] for m in METRICS}
    grouped=[g for g in groups.values() if len({r[1]["velocity_x"] for r in g})>=2]
    if not grouped:
        raise ValueError("no two different valid investigations")
    choices=[r[1] for r in sorted((r for g in grouped for r in g),key=lambda r:r[0],reverse=True)]
    return pick(choices) if pick is not None else choices[0]

PLAN_GRAMMAR=r'''root ::= "{" ws "\"hypotheses\"" ws ":" ws "[" ws str ws "," ws str ws "]" ws "," ws "\"tests\"" ws ":" ws "[" ws test ws "," ws test (ws "," ws test)? (ws "," ws test)? ws "]" ws "}"
test ::= "{" ws "\"why\"" ws ":" ws str ws "," ws "\"velocity_x\"" ws ":" ws num ws "," ws "\"metric\"" ws ":" ws str ws "," ws "\"predictions\"" ws ":" ws "[" ws num ws "," ws num ws "]" ws "}"
str ::= "\"" [^"\\\n\r]* "\""
num ::= "-"? [0-9]+ ("." [0-9]+)?
ws ::= [ \t\n\r]*
akari-active-trial-contract ::= "valid"'''

def design_trial(brain,context,senses,recalled,book,pick=None):
    last=recalled["latest"]
    history=book.experience(context)
    interests=book.attention(context)
    data={"past_experience":{k:last[k] for k in ("id","facts","purpose","goal","outcome")},
          "now":senses,"past_tests":[{k:h[k] for k in ("plan","observed","prediction_errors")}
                                    for h in history[:3]],
          "ghost_attention":interests,"available_measurements":list(METRICS)}
    prompt=("Reason from the prior outcome, whether successful, unsuccessful, or unexpected. What two different explanations "
            "fit the measured movement and falls? Use short, concrete hypotheses about the body's interaction with its goal. "
            "Propose two different desired velocities in 0-0.85 m/s. Keeping one previous value as a comparison is allowed if the earlier outcome gives a reason. "
            "Use the SAME measured quantity for both tests so their results are comparable. "
            "Each test's why is a sentence explaining which observed difference would discriminate, not a label. "
            "Each predictions array holds your two contrasting predictions, one per explanation. "
            "For terminated_early_fraction use 0-1; time 0-5.4 s; slip 0-1 m; velocity -1.2 to 1.2 m/s. "
            "These are predictions, not facts, and not a motion sequence. Return only hypotheses and tests. Given: "+
            json.dumps(data,ensure_ascii=False,allow_nan=False))
    output=brain.request("/completion",{"prompt":"<start_of_turn>user\n"+prompt+
           "<end_of_turn>\n<start_of_turn>model\n","grammar":PLAN_GRAMMAR,
           "temperature":.35,"n_predict":270},timeout=40)
    values=json.loads(output["content"])
    if not isinstance(values,dict) or set(values)!={"hypotheses","tests"}:
        raise ValueError("invalid Brain investigation")
    return {"from_experience_id":last["id"],**parse_plan(values,history,last.get("goal"),interests,pick=pick)}
