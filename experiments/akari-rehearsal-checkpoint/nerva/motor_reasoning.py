"""A learned body model searches actions for a purpose; never a motion catalog."""
import numpy as np

def solve_from_experience(samples,target,limit,*,seed=197,iterations=7):
    """Ensemble response model, cross-entropy search, explanation of factors.

    Sampling is over continuous controls, not replayed poses. Predictions are
    not measured results. The returned proxy is input magnitude, not energy.
    """
    if not samples or len(samples)<18:return None
    x=np.array([p[0] for p in samples],dtype=float)
    y=np.array([p[1] for p in samples],dtype=float)
    w=np.array([p[2] for p in samples],dtype=float)
    target=np.asarray(target,dtype=float)
    if x.ndim!=2 or y.ndim!=2 or target.shape!=(y.shape[1],) or not all(np.isfinite(v).all() for v in (x,y,w,target)):
        return None
    if np.any(w<=0.) or np.any(np.abs(x)>limit+1.e-7):return None
    weights=w/w.sum()
    samples_seen=(np.std(x,axis=0)>.003)
    if sum(samples_seen)<2:return None
    rng=np.random.default_rng(seed)
    models=[]
    for _ in range(5):
        idx=rng.choice(len(x),len(x),p=weights)
        X=x[idx];Y=y[idx]
        # Bootstrap models expose uncertainty caused by unequal experience.
        models.append(np.linalg.solve(X.T@X+np.eye(x.shape[1])*.0015,X.T@Y))
    models=np.array(models)
    mu=np.zeros(x.shape[1]); spread=np.where(samples_seen,limit*.50,0.)
    best=None
    has_feet=y.shape[1]>=15
    for _ in range(iterations):
        u=np.clip(rng.normal(mu,spread,(160,x.shape[1])),-limit,limit)
        pred=np.einsum("na,mae->mne",u,models)
        expected=pred.mean(axis=0)
        error=np.linalg.norm(expected-target,axis=1)
        unc=np.linalg.norm(pred.std(axis=0),axis=1)
        proxy=np.linalg.norm(u,axis=1)
        slide=np.maximum(np.linalg.norm(expected[:,[9,11]],axis=1),
                         np.linalg.norm(expected[:,[12,14]],axis=1)) if has_feet else 0.
        cost=error+.75*unc+.045*proxy+.5*slide
        top=np.argsort(cost)[:18]
        if best is None or cost[top[0]]<best[0]:best=(cost[top[0]],u[top[0]].copy(),expected[top[0]].copy(),float(unc[top[0]]))
        mu=u[top].mean(axis=0)
        spread=np.maximum(u[top].std(axis=0),np.where(samples_seen,limit*.015,0.))
    if best is None:return None
    score,command,pred,unc=best
    if np.linalg.norm(target-pred)+unc>=np.linalg.norm(target) or np.linalg.norm(command)<.014:return None
    influence=[]
    for j in np.flatnonzero(samples_seen):
        without=command.copy();without[j]=0.
        other=(without@models).mean(axis=0)
        change=float(np.linalg.norm(target-other)-np.linalg.norm(target-pred))
        if abs(change)>.0001:influence.append({"axis":int(j),"predicted_effect_if_omitted":round(change,5)})
    influence.sort(key=lambda v:-abs(v["predicted_effect_if_omitted"]))
    return {"command":[round(float(a),4) for a in command],
            "prediction":[round(float(a),5) for a in pred],
            "uncertainty":round(unc,5),"effect_hypotheses":influence[:6],
            "input_magnitude_proxy":round(float(np.linalg.norm(command)),5),
            "status":"unverified_counterfactual"}
