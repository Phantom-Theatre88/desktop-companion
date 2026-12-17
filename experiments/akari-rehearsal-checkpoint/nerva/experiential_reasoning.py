"""Generate counterfactual trials from measured contextual comparisons."""
from collections import defaultdict
import math
import numpy as np

def infer(history,context):
    matched=[r for r in history if r.get("context")==context and r.get("source")=="measured"]
    by=defaultdict(list)
    for i,a in enumerate(matched):
        for b in matched[i+1:]:
            x,y=a["factors"],b["factors"]
            if not x or set(x)!=set(y):continue
            delta={k:abs(x[k]-y[k]) for k in x}
            changed=[k for k in x if delta[k]>=.07]
            if len(changed)!=1 or sum(sorted(delta.values())[:-1])>.09:continue
            k=changed[0]
            lo,hi=(a,b) if x[k]<y[k] else (b,a)
            for outcome in set(a["result"])&set(b["result"]):
                p,q=lo["result"][outcome],hi["result"][outcome]
                if p is None or q is None or not (math.isfinite(p) and math.isfinite(q)):continue
                by[k,outcome].append((q-p,lo["id"],hi["id"]))
    report=[]
    for (factor,outcome),samples in sorted(by.items()):
        used=set(); independent=[]
        for d,a,b in samples:
            if a in used or b in used:continue
            used.update((a,b)); independent.append((d,a,b))
        if not independent:continue
        diffs=[d for d,_,_ in independent]
        med=float(np.median(diffs))
        sign=sum((d>=0)==(med>=0) for d in diffs)/len(diffs)
        report.append({"factor":factor,"outcome":outcome,"difference":round(med,4),
                       "independent_pairs":len(diffs),"agreement":round(sign,3),"status":"hypothesis",
                       "measured_pairs":[[a,b] for _,a,b in independent[:4]]})
    return sorted(report,key=lambda r:(-r["independent_pairs"],-r["agreement"],-abs(r["difference"])))

def counterfactual_options(current,bounds,history,context,*,limit=8):
    """Invent untried bounded interventions; predictions are not observations."""
    if set(current)!=set(bounds):raise ValueError("wrong factor domain")
    for k,(lo,hi) in bounds.items():
        if not (math.isfinite(lo) and math.isfinite(hi) and lo<=current[k]<=hi and hi>lo):
            raise ValueError("invalid intervention limits")
    hints=infer(history,context)
    ranked=[]
    for h in hints:
        if h["factor"] not in current or abs(h["difference"])<.015 or h["outcome"]=="economy":continue
        ranked.append((h["factor"],1 if h["difference"]>0 else -1,h))
    for k in bounds:ranked.extend(((k,-1,None),(k,1,None)))
    proposed=[]
    for factor,sign,h in ranked:
        lo,hi=bounds[factor]
        for width in (.12,.24,.40):
            x={**current,factor:round(float(np.clip(current[factor]+sign*width*(hi-lo),lo,hi)),5)}
            if x==current or any(x==p["test"] for p in proposed):continue
            if any(r.get("context")==context and set(r["factors"])==set(x) and
                   all(abs(r["factors"][k]-x[k])<.025 for k in x) for r in history):continue
            proposed.append({"test":x,"varied":factor,"basis":h,"not_an_observation":True})
            break
        if len(proposed)>=limit:break
    return proposed
