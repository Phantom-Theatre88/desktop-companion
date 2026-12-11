"""Live Godot paired held-out runs. Read the operational DB only to make one snapshot."""
import argparse,asyncio,sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path
from runtime import living
from world_verify import dump
from embodied_ghost import EmbodiedGhost
from ghost_clock import wall_ms
from motor_practice import MotorPractice
from cart_practice import CartPractice

HERE=Path(__file__).resolve().parent
LABEL={'approach':'接近','cart_watch':'見送り','cart_avoid':'回避'}
CASES=(('approach',41252,9,1.33,False,0.,1.),
       ('cart_watch',41251,0,1.19,True,0.,1.),
       ('cart_avoid',41251,0,1.19,True,.62,1.),
       ('approach',41248,0,1.02,False,0.,1.),
       ('cart_watch',41250,9,1.19,True,0.,1.21),
       ('cart_avoid',41250,9,1.19,True,.62,1.21))
def log(msg):
    line=datetime.now().astimezone().strftime('%H:%M:%S')+' '+msg
    print(line,flush=True)
    with (HERE/'進行.log').open('a',encoding='utf-8') as f:f.write(line+'\n')
def copy(src,dst):
    dst.mkdir(parents=True)
    with closing(sqlite3.connect((src/'ghost.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as a, closing(sqlite3.connect(dst/'ghost.sqlite3')) as b:
        a.backup(b)
def stats(d):
    with closing(sqlite3.connect((d/'ghost.sqlite3').resolve().as_uri()+'?mode=ro',uri=True)) as db:
        motor=MotorPractice(db,'frozen',version=6)
        cart=CartPractice(db,'frozen')
        walks=motor.history()
        box={k:cart.rows(k) for k in LABEL if k!='approach'}
        return {'approach':motor.champion(walks),**{s:cart.winner(s) for s in box}}, {'approach':sorted({r[0] for r in walks}),**{s:sorted({r[0] for r in vals}) for s,vals in box.items()}},[len(walks),*(len(box[k]) for k in box)]
async def take(snapshot,trial,case,mode,visible):
    skill,seed,beat,d,box,z,pace=case
    actor=trial/mode
    copy(snapshot,actor)
    w=trial/(mode+'-world')
    w.mkdir()
    t=wall_ms()
    name='初期値' if mode=='baseline' else '学習済み（固定）'
    title=f'Godot ｜ AKARI 初見比較 ｜ {trial.name} ｜ {name}'
    dump(w/'world-clock.json',dict(version=1,seed=seed,epoch_ms=t,beat_ms=60000,comparison_label=title))
    # Shared awake test condition, not a request for an action or a change to the source.
    g=EmbodiedGhost(actor/'ghost.sqlite3',at_ms=t)
    rt=g.runtime
    rt.curiosity=.80 if not box else .34
    if not box:rt.comfort=.70
    rt.boredom=.08
    rt.sleepiness=.12
    rt.action='idle'
    rt.sleep_started_ms=None
    rt.last_meaningful_ms=rt.last_sleepiness_ms=rt.elapsed_ms
    g.focus=None
    g.advance(0)
    g.checkpoint(at_ms=t)
    g.memory.close()
    log(f'{trial.name} {name} 開始 ｜ Ghostへの動作指示なし')
    run=await living(actor,cycles=1,continuous=True,embodied=True,world_base=w,accelerated=True,
                     visible=visible,practice_mode=mode,practice_mixed=True,practice_open_stride=True,
                     practice_torso_counter=True,practice_scenes=[(seed,beat,d,box,z,pace)])
    x=run['trace'][0]
    log(f"{trial.name} {name} ｜ Ghost: {x['intent']['intent']} → 身体: {x['body']['world_status']} ｜ 設定{x['movement_practice'].get('recipe','–')}")
    return x
def judge(a,b,case,selection,seen):
    skill=case[0]
    xs=[a,b]
    aa,bb=[x['movement_practice'] for x in xs]
    info=dict(before=aa,after=bb,decisions=[x['intent']['intent'] for x in xs],outcomes=[x['body']['world_status'] for x in xs])
    if not all(x['seen'].get('cue') is None and x['intent']['id']==x['body']['id'] and x['intent']['intent']==skill for x in xs):
        return {**info,'status':'Ghostの選択が揃わず'}
    if aa.get('scene')!=bb.get('scene') or bb.get('scene') in [None,*seen] or aa.get('recipe')!=0 or bb.get('recipe')!=selection:
        return {**info,'status':'比較条件外'}
    if not (aa.get('safe') and bb.get('safe')):
        return {**info,'status':'身体の計測・安全基準に未達'}
    keys=('upper','legs','seconds') if skill=='approach' else ('yaw_error_rad','head_rate')
    ratios={k:bb[k]/max(aa[k],1e-8) for k in keys}
    if skill=='approach':
        u,l,t=[ratios[k] for k in keys]
        good=u<1.12 and l<1.12 and t<1.27 and .58*u+.42*l<.985
    else:
        e,s=[ratios[k] for k in keys]
        good=e<.985 and s<1.28
    return {**info,'ratios':ratios,'status':'技術基準クリア' if good else '改善・副作用の基準に未達'}
async def main(out,visible):
    out.mkdir()
    src=HERE/'身体学習データ/同じAKARI'
    snap=out/'固定原本'
    copy(src,snap)
    winners,seen,counts=stats(snap)
    log(f'初見比較開始・本体データは読み取りのみ ｜ 採用設定 {list(winners.values())} ｜ 覚醒条件を比較用コピーのみ統一')
    results=[]
    for i,c in enumerate(CASES,1):
        skill=c[0]
        dest=out/f'{i:02} {LABEL[skill]}'
        result={}
        try:
            if not winners[skill]:
                raise ValueError('採用済み設定がない')
            a,b=[await take(snap,dest,c,m,visible) for m in ('baseline','frozen')]
            assert all(stats(dest/m)[2]==counts for m in ('baseline','frozen')), '比較側に学習の書き込みを検出'
            result=judge(a,b,c,winners[skill],seen[skill])
        except (TimeoutError,RuntimeError,AssertionError,ValueError) as e:
            result={'status':'比較不能','reason':str(e)}
        results.append(dict(setup=c,**result))
        dump(out/'結果.json',dict(winners=winners,training_scenes=seen,training_rows=counts,completed=i,total=len(CASES),cases=results))
        log(f'{dest.name} ｜ {result["status"]} {result.get("ratios",result.get("reason",""))}')
    log('初見比較の全6条件が終了。数値は動作の自然さやGhostの判断学習の合格判定ではない。')
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('out',type=Path)
    p.add_argument('--visible',action='store_true')
    a=p.parse_args()
    asyncio.run(main(a.out.resolve(),a.visible))
