"""Learn natural behavior from compared trajectories, never from 'arrived fast'.

The model sees measured observation/transition features, not actuator targets
to imitate. No motion files are played and no trajectory is selected here.
"""
from dataclasses import dataclass
import math
import numpy as np

def reward_for_experience(*, natural_probability, task_progress, efficiency):
    """Different signals. Efficiency may only improve a natural, useful outcome."""
    if natural_probability is None:
        return 0.,0.
    if not all(math.isfinite(x) for x in (natural_probability,task_progress,efficiency)):
        raise ValueError("nonfinite experiential signal")
    p=float(np.clip(natural_probability,0.,1.))
    # Efficiency can never compensate for an unqualified or counterproductive action.
    return 2*(p-.5), (max(0.,min(1.,efficiency))*min(1.,task_progress)
                       if p>=.70 and task_progress>0 else 0.)

@dataclass(frozen=True)
class ComparedTrajectories:
    left: np.ndarray
    right: np.ndarray
    preference: float
    scene: str
    source: str

class NaturalnessModel:
    """Broadly follows compared-segment reward learning (Christiano et al. 2017).

    Uses a per-transition neural reward; independent held-out scenes are
    required before the model can supply a naturalness signal. Numerical
    values are diagnostic scores, not universal biological ground truth.
    """
    def __init__(self,feature_count,version,seed=3):
        import torch
        from torch import nn
        if type(feature_count) is not int or not 1<=feature_count<=128:raise ValueError("unsupported feature count")
        self.version=version
        self.feature_count=feature_count
        self.checked=False
        with torch.random.fork_rng():
            torch.manual_seed(seed)
            self.net=nn.Sequential(nn.Linear(feature_count,32),nn.Tanh(),
                                   nn.Linear(32,32),nn.Tanh(),nn.Linear(32,1))
        self.optimizer=torch.optim.Adam(self.net.parameters(),lr=.004)

    def _validate(self,item):
        if item.source not in {"verified_human_comparison","test_fixture"} or not item.scene:
            raise ValueError("comparison must be traceable")
        if item.preference not in (0.,.5,1.):raise ValueError("invalid interpretation of feedback")
        for a in (item.left,item.right):
            if (a.ndim!=2 or a.shape[1]!=self.feature_count or not 2<=len(a)<=240
                or not np.isfinite(a).all()):raise ValueError("invalid measured feature window")
        if len(item.left)!=len(item.right):
            raise ValueError("pair lengths must match to avoid duration bias")

    def fit(self,train,held_out,*,epochs=50):
        import torch
        from torch.nn.functional import binary_cross_entropy_with_logits
        self.checked=False
        all_rows=list(train)+list(held_out)
        if len(train)<4 or len(held_out)<2:raise ValueError("insufficient comparison evidence")
        for p in all_rows:self._validate(p)
        if {x.scene for x in train} & {x.scene for x in held_out}:
            raise ValueError("validation scenes must not be used for training")
        if len({p.source for p in all_rows})!=1:raise ValueError("cannot mix fixture and human judgments")
        def logits(rows):
            def score(a):
                return self.net(torch.as_tensor(a,dtype=torch.float32)).sum()
            return torch.stack([score(p.left)-score(p.right) for p in rows])
        labels=torch.tensor([x.preference for x in train],dtype=torch.float32)
        for _ in range(epochs):
            self.optimizer.zero_grad()
            loss=binary_cross_entropy_with_logits(logits(train),labels)
            loss.backward()
            self.optimizer.step()
        with torch.no_grad():
            probs=torch.sigmoid(logits(held_out)).tolist()
        stated=[x.preference for x in held_out]
        binary=[(p,t) for p,t in zip(probs,stated) if t!=.5]
        accuracy=(sum((p>=.5)==bool(t) for p,t in binary)/len(binary)) if binary else None
        self.checked=bool(accuracy is not None and accuracy>=.75)
        self.runtime_evidence=all(p.source=="verified_human_comparison" for p in all_rows)
        # A synthetic success can never enable shaping of AKARI's motor learning.
        return {"trained":True,"held_out_accuracy":accuracy,"human_evidence":self.runtime_evidence,
                "eligible":self.checked and self.runtime_evidence}

    def outcome_probability(self,features):
        import torch
        if not (self.checked and self.runtime_evidence):return None
        x=np.asarray(features,dtype=float)
        if x.shape!=(self.feature_count,) or not np.isfinite(x).all():return None
        with torch.no_grad():
            # Bradley-Terry training establishes preferences, not an absolute
            # scale. Normalize relative to the neutral example if supplied by
            # the evaluation corpus; otherwise no pointwise motor reward yet.
            ref=getattr(self,"neutral_transition",None)
            if ref is None:return None
            raw=self.net(torch.as_tensor(x,dtype=torch.float32))
            neutral=self.net(torch.as_tensor(ref,dtype=torch.float32))
            return float(torch.sigmoid(raw-neutral).item())

    def set_verified_reference(self, features):
        x=np.asarray(features,dtype=float)
        if x.shape!=(self.feature_count,) or not np.isfinite(x).all():
            raise ValueError("invalid baseline reference")
        self.neutral_transition=x

BODY_FEATURE_VERSION="mujoco-humanoid-local-43/v1"

def fit_local_corpus(path,*,version,features):
    """Data-only import. Every pair names its independently reviewed scene."""
    import json
    from pathlib import Path
    path=Path(path)
    if path.stat().st_size>8_000_000:raise ValueError("oversize motion comparison corpus")
    doc=json.loads(path.read_text(encoding="utf-8"))
    if doc.get("version")!=version:raise ValueError("comparison features do not match this body")
    def rows(key):
        return [ComparedTrajectories(np.asarray(p["left"],dtype=float),np.asarray(p["right"],dtype=float),
                p["preference"],p["scene"],p["source"]) for p in doc[key]]
    estimator=NaturalnessModel(features,version)
    report=estimator.fit(rows("training"),rows("held_out"))
    if not report["eligible"]:raise ValueError("human-like naturalness could not be learned from independent judgments")
    estimator.set_verified_reference(doc["reviewed_boundary_transition"])
    return estimator,report
