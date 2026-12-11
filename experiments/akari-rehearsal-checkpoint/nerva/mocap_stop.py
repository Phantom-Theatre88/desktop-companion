"""Teach stopping from measured human demonstrations, never play back a pose clip."""
import argparse,asyncio,hashlib,json,math,sqlite3,statistics
from datetime import datetime
from pathlib import Path
import numpy as np
from runtime import living
from ghost_clock import wall_ms
from verify_mixed_frozen import copy
from embodied_ghost import EmbodiedGhost
from world_verify import dump
from motor_practice import MotorPractice,RECIPES

ROOT=Path(__file__).resolve().parent
PRESET=6   # Existing mixed rehearsal champion. Not reset to the older untuned walk.
OPTIONS=(.69,.46,.32,.22)
VER=7
TEACH=("131_01","16_33")
UNSEEN=("16_34",)
def stop_feature(t,p):
    t,p=np.asarray(t),np.asarray(p)
    if p.ndim==1:p=p[:,None]
    if len(t)<12 or np.any(np.diff(t)<=0):raise ValueError("too few or unordered movement samples")
    grid=np.linspace(t[0],t[-1], max(12,int((t[-1]-t[0])*100)+1))
    pos=np.column_stack([np.interp(grid,t,p[:,i]) for i in range(p.shape[1])])
    # A 0.18 s centered slope balances sign jitter and comparable sampling rates.
    lag=9
    vt=grid[lag:-lag]
    v=np.linalg.norm(pos[2*lag:]-pos[:-2*lag],axis=1)/(grid[2*lag:]-grid[:-2*lag])
    if len(vt)<25:raise ValueError("movement trace too short")
    amp=float(np.quantile(v,.80))
    if amp<1e-5:raise ValueError("no walking segment")
    rel=v/amp
    tail=[i for i,r in enumerate(rel) if r<.2 and np.all(rel[i:]<.27)]
    if not tail:raise ValueError("stop was not captured")
    end=tail[0]
    start=next((i for i in range(end-1,-1,-1) if rel[i]>=.8),None)
    if start is None or vt[end]-vt[start]<.07:raise ValueError("no clear braking interval")
    return {'fade_s':float(vt[end]-vt[start]),'cruise_native_s':amp,
            'stop_s':float(vt[end]),'normalized_speed':np.interp(np.linspace(0,1,9),(vt[start:end+1]-vt[start])/(vt[end]-vt[start]),rel[start:end+1]).tolist()}
def teacher():
    result={}
    for key in (*TEACH,*UNSEEN):
        p=ROOT/'手本/CMU'/f'{key}.amc'
        data=p.read_bytes()
        xyz=np.array([list(map(float,line.split()[1:4])) for line in data.decode().splitlines() if line.startswith('root ')])
        result[key]={**stop_feature(np.arange(len(xyz))/120,xyz[:,[0,2]]),'fps':120,'use':'train' if key in TEACH else 'held-out-reference',
          'sha256':hashlib.sha256(data).hexdigest(),'url':f'https://mocap.cs.cmu.edu/subjects/{int(key.split("_")[0])}/{key}.amc'}
    return result
def note(s):
    line=datetime.now().astimezone().strftime("%H:%M:%S")+' '+s
    print(line,flush=True)
    with (ROOT/'進行.log').open('a') as f:f.write(line+'\n')

class StopCoach(MotorPractice):
    def __init__(self,db,mode,version=None):
        super().__init__(db,mode,version=VER)
        self.refs=teacher()
        self.target=statistics.median(self.refs[k]['fade_s'] for k in TEACH)
    def champion(self,rows):
        eligible=[]
        for i in range(1,len(OPTIONS)):
            ratios=[]
            for s in set(x[0] for x in rows):
                a=[r for r in rows if r[0]==s and r[1]==0]
                b=[r for r in rows if r[0]==s and r[1]==i]
                if not (a and b):continue
                if not all(r[-1] for r in a+b):break
                avg=lambda group,k:statistics.mean(x[k] for x in group)
                if avg(b,2)>=avg(a,2)-.025 or avg(b,3)>1.15*avg(a,3) or avg(b,4)>1.15*avg(a,4):break
                ratios.append(avg(b,2))
            else:
                if len(ratios)>=2:eligible.append((statistics.mean(ratios),i))
        return min(eligible,default=(math.inf,0))[1]
    def propose(self,seen,reply):
        plan=super().propose(seen,reply)
        if not plan:return None
        rows=self.history()
        choice=self.champion(rows) if self.mode != 'baseline' else 0
        if self.mode=='train':
            tried={x[1] for x in rows if x[0]==plan['scene']}
            choice=next((i for i in range(len(OPTIONS)) if i not in tried),choice)
        return {**plan,'recipe':choice,'settings':{**RECIPES[PRESET],'brake_curve':OPTIONS[choice]},
                'reference_fade_s':self.target}
    def accept(self,plan,body,uid):
        if not plan:return {'state':'no-practice'}
        # Validate the same real body gates, without writing old proxy metrics to the new lesson.
        mode=self.mode
        try:
            self.mode='baseline'
            guarded=super().accept(plan,body,uid)
        finally:self.mode=mode
        if 'seconds' not in guarded:return guarded
        trace=body['locomotion']['trace']
        try:
            f=stop_feature([x['t'] for x in trace],[x['hip_z'] for x in trace])
            dist=abs(f['fade_s']-self.target)
        except ValueError:
            f={'fade_s':None}
            dist=10.
        good=bool(guarded['safe'] and f['fade_s'] is not None)
        if mode=='train':
            with self.db:self.db.execute('INSERT OR IGNORE INTO nerve_practice VALUES (?,?,?,?,?,?,?,?)',
                (self.rule,uid,plan['scene'],plan['recipe'],dist,guarded['legs'],guarded['seconds'],int(good)))
        return dict(guarded,state='recorded' if mode=='train' and good else ('frozen' if good else 'rejected'),safe=good,
                    human_stop_error_s=dist,stop_fade_s=f['fade_s'],selected_after=self.champion(self.history()))

def setup(a,d,seed=41248):
    t=wall_ms()
    g=EmbodiedGhost(a/'ghost.sqlite3',at_ms=t)
    rt=g.runtime
    rt.curiosity=.80;rt.comfort=.70;rt.boredom=.08;rt.sleepiness=.12
    rt.action='idle';rt.sleep_started_ms=None
    rt.last_meaningful_ms=rt.last_sleepiness_ms=rt.elapsed_ms
    g.focus=None;g.advance(0);g.checkpoint(at_ms=t);g.memory.close()
    d.mkdir()
    dump(d/'world-clock.json',dict(version=1,seed=seed,epoch_ms=t,beat_ms=60000,
        comparison_label="Godot ｜ AKARI 人の手本で稽古 ｜ 停止の減速"))
async def run(out):
    out.mkdir()
    actor=out/'稽古中のAKARI'
    copy(ROOT/'身体学習データ/同じAKARI',actor)
    refs=teacher()
    dump(out/'手本.json',refs)
    note("CMU手本｜減速 80→20%: "+str({k:round(r['fade_s'],2) for k,r in refs.items()})+" 秒。16_34は手本選択に使わない。元データは変更しない。")
    stage=out/'舞台'
    setup(actor,stage)
    def step(x):
        m=x['movement_practice']
        note(f"手本あり稽古 {x['step']+1} ｜ Ghost {x['intent']['intent']} → {x['body']['world_status']} ｜ 設定 {m.get('recipe','–')} ｜ 減速 {m.get('stop_fade_s','–')} 秒／採用 {m.get('selected_after','–')}")
    r=await living(actor,cycles=12,continuous=True,embodied=True,visible=True,world_base=stage,accelerated=True,
        practice_mode='train',practice_open_stride=True,practice_torso_counter=True,
        practice_scenes=[(41248,0,1.14),(41252,9,1.29)],practice_target=8,practice_progress=step,practice_class=StopCoach)
    with sqlite3.connect(actor/'ghost.sqlite3') as db:
        tutor=StopCoach(db,'frozen')
        rows=tutor.history()
        winner=tutor.champion(rows)
    result={'train_rows':rows,'winner':winner,'takes':r['steps'],'reference_fade_s':statistics.median(refs[k]['fade_s'] for k in TEACH)}
    if winner:
        variants=[]
        for mode in ('baseline','frozen'):
            a=out/mode
            copy(actor,a)
            w=out/(mode+'-world')
            setup(a,w)
            ww=w/'world-clock.json'; cfg=json.loads(ww.read_text())
            cfg['comparison_label']='Godot ｜ AKARI 停止・初見 ｜ '+('稽古前' if mode=='baseline' else '学習固定')
            dump(ww,cfg)
            rr=await living(a,cycles=1,continuous=True,embodied=True,visible=True,world_base=w,accelerated=True,
               practice_mode=mode,practice_open_stride=True,practice_torso_counter=True,
               practice_scenes=[(41248,0,1.33)],practice_class=StopCoach)
            x=rr['trace'][0]
            variants.append({'intent':x['intent']['intent'],'cue':x['seen']['cue'],'body':x['body']['world_status'],**x['movement_practice']})
        a,b=variants
        result['held_out']=variants
        result['technical_pass']=bool(a.get('safe') and b.get('safe') and a.get('scene')==b.get('scene') and b.get('scene') not in {x[0] for x in rows}
                  and a.get('cue') is None and b.get('cue') is None and b.get('recipe')==winner
                  and b['human_stop_error_s']<a['human_stop_error_s'] and b['seconds']<=1.15*a['seconds'])
    dump(out/'結果.json',result)
    note(f"手本あり稽古終了｜観察{r['steps']}｜採用設定{winner}｜初見で技術基準 {result.get('technical_pass','未実施')}。目視の自然さは別判定。")
if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('out',type=Path,nargs='?')
    a=parser.parse_args()
    if a.out:asyncio.run(run(a.out.resolve()))
    else:print(json.dumps(teacher(),ensure_ascii=False,indent=2))
