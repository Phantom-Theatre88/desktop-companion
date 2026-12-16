"""CMU observations as an unordered covariance prior, not action or clip playback.

A lesson contains only aggregate joint variation. No absolute pose, route,
frame sequence, position, semantic intent, or virtual experience is loaded.
Raw CMU files stay local. See https://mocap.cs.cmu.edu/.
"""
import hashlib
import json
import math
import re
from pathlib import Path
from statistics import fmean

CHANNELS=("lfemur","ltibia","lfoot","rfemur","rtibia","rfoot")
INDICES=(8,9,10,11,12,13)
LAG=6  # six 120 Hz observations = 50 ms of human joint variation
CAP=.075

def variation(path):
    raw=path.read_bytes()
    if b":DEGREES" not in raw or b":FULLY-SPECIFIED" not in raw:
        raise ValueError("Expected a fully specified degree AMC.")
    rows=[]
    frame=None
    for line in raw.decode("ascii").splitlines():
        parts=line.split()
        if not parts:
            continue
        name=parts[0]
        if name.isdigit():
            if int(name)!=len(rows)+1:
                raise ValueError("Missing or unordered frame.")
            frame={}
            rows.append(frame)
        elif name in CHANNELS:
            if frame is None or name in frame or len(parts)<2:
                raise ValueError("Invalid joint frame.")
            angle=float(parts[1])
            if not math.isfinite(angle) or abs(angle)>180:
                raise ValueError("Invalid joint angle.")
            frame[name]=angle
    if len(rows)<120 or any(set(r)!=set(CHANNELS) for r in rows):
        raise ValueError("Incomplete joint motion.")
    deltas=[tuple(math.radians(rows[i+LAG][k]-rows[i][k]) for k in CHANNELS)
            for i in range(0,len(rows)-LAG,LAG)]
    meta=dict(id=path.stem,sha256=hashlib.sha256(raw).hexdigest(),windows=len(deltas))
    return deltas,meta

def summarize(samples):
    center=[fmean(row[i] for row in samples) for i in range(6)]
    # The motion statistics are unsigned with respect to translation. Mirror
    # left/right and remove drift; the lessons offer no movement destination.
    residual=[tuple(x-m for x,m in zip(row,center)) for row in samples]
    residual += [r[3:]+r[:3] for r in residual]
    moments=[[fmean(r[i]*r[j] for r in residual) for j in range(6)] for i in range(6)]
    total=sum(moments[i][i] for i in range(6))
    if total<1e-8:
        raise ValueError("No measured variation.")
    # Shrink toward independent axes so demonstrations never prohibit
    # novel combinations; this is a prior, not a permitted-movement list.
    return [[round(.72*moments[i][j]*6/total+(.28 if i==j else 0.),8)
             for j in range(6)] for i in range(6)]

def lesson(paths):
    if len({p.stem for p in paths})!=len(paths) or len(paths)<2:
        raise ValueError("Provide at least two distinct clips.")
    weighted=[]
    records=[]
    for p in paths:
        if not re.fullmatch(r"\d+_\d+",p.stem):
            raise ValueError("Expected CMU subject_clip filename.")
        samples,meta=variation(p)
        weighted.append(summarize(samples))
        records.append(meta)
    return dict(version=1,source="https://mocap.cs.cmu.edu/",fps=120,lag=LAG,
        channels=list(CHANNELS),sources=records,
        covariance=[[round(fmean(x[i][j] for x in weighted),8) for j in range(6)] for i in range(6)])

def factor(matrix):
    if not isinstance(matrix,list) or len(matrix)!=6 or any(not isinstance(r,list) or len(r)!=6 for r in matrix):
        raise ValueError("Expected six axes.")
    if any(type(v) not in (int,float) or not math.isfinite(v) or abs(v)>6 for r in matrix for v in r):
        raise ValueError("Invalid variation matrix.")
    if any(abs(matrix[i][j]-matrix[j][i])>1e-6 for i in range(6) for j in range(6)):
        raise ValueError("Variation matrix is not symmetric.")
    l=[[0.]*6 for _ in range(6)]
    for i in range(6):
        for j in range(i+1):
            v=matrix[i][j]-sum(l[i][k]*l[j][k] for k in range(j))
            if i==j:
                if v<=1e-5:raise ValueError("Variation matrix is not positive definite.")
                l[i][j]=math.sqrt(v)
            else:l[i][j]=v/l[j][j]
    return l

class Tutor:
    def __init__(self,record):
        if record.get("version")!=1 or record.get("channels")!=list(CHANNELS):
            raise ValueError("Incompatible lesson.")
        self.factor=factor(record["covariance"])

    def draw(self,rng):
        z=[rng.gauss(0.,.028) for _ in range(6)]
        delta=[sum(a*b for a,b in zip(row,z)) for row in self.factor]
        scale=min(1.,CAP/max(1e-12,*(abs(d) for d in delta)))
        return [round(d*scale,4) for d in delta]

def installed_tutor():
    path=Path(__file__).with_name("cmu_kinetic_lesson.json")
    try:
        return Tutor(json.loads(path.read_text(encoding="utf-8")))
    except (OSError,ValueError,KeyError,TypeError,AttributeError):
        return None

if __name__=="__main__":
    import argparse
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("clips",nargs="+",type=Path)
    p.add_argument("--output",required=True,type=Path)
    args=p.parse_args()
    args.output.write_text(json.dumps(lesson(args.clips),indent=2)+"\n",encoding="utf-8")
