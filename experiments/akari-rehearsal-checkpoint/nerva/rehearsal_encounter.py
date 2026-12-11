"""Local successive rehearsals with independent world events and measured feedback."""
import argparse, asyncio, random, statistics, time
from pathlib import Path
from rehearsal_live import ROOT, ACTOR as ORIGINAL, SCENES as BASE_SCENES, INTENT, BODY, jp, log, feedback
from runtime import living
from mocap_stop import StopCoach, setup
from verify_mixed_frozen import copy
from world_verify import dump
from ghost_clock import wall_ms

def pair(room,mode,z,label):
    start=(41248,0,z,False,0.,1.0)
    return (start+(label,mode,room),start+("同じ場面の続き｜直前の位置から再判断","follow",room))

# Each two-take sequence preserves the actor's position. These are WORLD events,
# not action cues; the intervention is not visible until it happens.
TEST=(*pair("stage-wing","cross",1.34,"舞台袖｜接近中に人が通路へ"),
      *pair("loading-area","pass",1.33,"搬入口｜人が脇を通る"),
      *pair("backstage-hall","cross-late",1.36,"楽屋前｜反対側から遅れて人が入る"))
SCENES=(*TEST, BASE_SCENES[2],BASE_SCENES[5],
        *pair("loading-area","cross",1.36,"搬入口｜今度は人が進路に入る"),
        *pair("stage-wing","pass-late",1.35,"舞台袖｜今度は人が脇を通る"),
        BASE_SCENES[8],BASE_SCENES[0],
        *pair("backstage-hall","pass-late",1.30,"楽屋前｜人は通路の脇で止まる"),
        *pair("stage-wing","solo",1.30,"舞台袖｜誰も入ってこない"))

def curriculum():
    # Vary order and timing while retaining complete linked scenes and
    # matched families of observations for comparison across rounds.
    blocks=[]
    for i, scene in enumerate(SCENES):
        if len(scene)<8:blocks.append((scene,))
        elif scene[7]!="follow":blocks.append((scene,SCENES[i+1]))
    rng=random.Random()
    result=list(TEST)
    for _ in range(24):
        rng.shuffle(blocks)
        for block in blocks:
            jitter=round(rng.uniform(-.11,.16),3)
            for row in block:
                result.append(row+(jitter,) if len(row)>7 else row)
    return tuple(result)

class EncounterCoach(StopCoach):
    CAPS=(.24,.20,.17)
    def __init__(self,db,mode,version=None):
        super().__init__(db,mode,version)
        db.execute('CREATE TABLE IF NOT EXISTS encounter_practice(trial TEXT PRIMARY KEY, room TEXT, candidate INTEGER, drift REAL, settle REAL, safe INTEGER)')
    def records(self):
        return list(self.db.execute("SELECT room,candidate,drift,settle,safe FROM encounter_practice"))
    def selected(self):
        scores=[]
        rows=self.records()
        for c in range(1,len(self.CAPS)):
            related=[]
            for r in {x[0] for x in rows}:
                a=[x for x in rows if x[0]==r and x[1]==0]
                b=[x for x in rows if x[0]==r and x[1]==c]
                if len(a)<2 or len(b)<2:continue
                if not all(x[4] for x in b): break
                d=lambda g,k:statistics.mean(x[k] for x in g)
                if d(b,2)>d(a,2)-.005 or d(b,3)>d(a,3)+.06:break
                related.append(d(b,2))
            else:
                if len(related)>=2:scores.append((statistics.mean(related),c))
        return min(scores,default=(0,0))[1]
    def propose(self,seen,reply):
        plan=super().propose(seen,reply)
        room=seen["place"]
        if not plan or room not in {"stage-wing","loading-area","backstage-hall"}:return plan
        rows=[x for x in self.records() if x[0]==room]
        counts=[sum(x[1]==i for x in rows) for i in range(len(self.CAPS))]
        k=min(range(len(counts)),key=counts.__getitem__) if self.mode=="train" and (min(counts)<3 or len(rows)%6==0) else self.selected()
        plan["encounter_candidate"]=k
        plan["encounter_room"]=room
        plan["settings"]={**plan["settings"],"encounter_stride":self.CAPS[k]}
        return plan
    def accept(self,plan,body,uid):
        e=body.get('locomotion',{}).get('encounter_stop')
        if not e or not plan or "encounter_candidate" not in plan or body["world_status"]!="path_interrupted":
            if plan and "encounter_candidate" in plan:
                # These comparison scenes must not mix with the prior stop lesson.
                return {"state":"comparison","recipe":plan["recipe"]}
            return super().accept(plan,body,uid)
        l=body['locomotion']
        safe=(l['settled'] and body['constraints_ok'] and l['support_error_m']<.012
              and 0<=e['extra_m']<=.24 and 0<=e['stop_s']<1.30 and body.get('witnessed_movement',{}).get('ahead_m',0)>.15)
        cid=plan['encounter_candidate']
        if self.mode=='train':
            with self.db:self.db.execute("INSERT OR IGNORE INTO encounter_practice VALUES(?,?,?,?,?,?)",
                (uid,plan['encounter_room'],cid,e['extra_m'],e['stop_s'],int(safe)))
        return {'state':'recorded' if safe and self.mode=='train' else 'rejected','safe':safe,'recipe':cid,
                'selected_after':self.selected(),'encounter':e}

async def main(root,check):
    root.mkdir(parents=True,exist_ok=True)
    a=root/'同じAKARI'; w=root/'舞台'
    if not a.exists():
        if check:
            from rehearsal_live import BASE
            copy(BASE,a)
            setup(a,w)
        else:
            copy(ORIGINAL,a)
    w.mkdir(exist_ok=True)
    dump(w/'world-clock.json',{'version':1,'seed':41248,'epoch_ms':wall_ms(),'beat_ms':60000,'continuous_training':True})
    scenes=TEST if check else curriculum()
    trace=[]
    def assess(x):
        j=x['step']; scene=scenes[j%len(scenes)]
        action=x['intent']['intent']; target=x['intent'].get('object',''); b=x['body']; status=b['world_status']
        e=b.get('locomotion',{}).get('encounter_stop'); m=x['movement_practice']
        if e:
            review=f"進路変化を検知後、停止まで {e['stop_s']:.2f} 秒／前進 {100*e['extra_m']:.1f} cm。接地・余裕 {'基準内' if m.get('safe') else '要修正'}。"
        elif len(scene)>7 and scene[7]=="follow":
            review=("前の位置から再観測。人に気づいたかと、選び直した行動を分けて確認。"
                    if status!="occluded" else "人で対象が隠れた。見えなかったことを成功として数えない。")
        elif len(scene)>7 and b.get("witnessed_movement",{}).get("visible"):
            review="人が視界へ入った。進路が開いていた場合、人がいるだけで止める必要はない。"
        elif len(scene)>7:
            review="人が見えたという証拠なし。存在や気づきを推測で成功扱いしない。"
        else:review=feedback(x)
        reason={'detail_out_of_view_own_curiosity':'自分の好奇心で近づいた','unfinished_goal':'前の目的を継続','own_curiosity_and_experience':'目の前の対象を選択','own_sleepiness':'眠気','known_relationship_and_current_attention':'人物の記憶と現在の注意','recalled_context_of_person':'人物の記憶','object_no_longer_perceived':'対象を見失った','no_worthwhile_visible_goal':'いまは待つ'}.get(x['intent']['reason'],x['intent']['reason'])
        c={'scene':scene[6],'intent':jp(action,INTENT)+(f"（{target}）" if target else ""),
           'body':jp(status,{**BODY,'observed':'観察した','acknowledged':'挨拶を返した','occluded':'視界を遮られた','not_aligned':'視線が届かなかった','idle':'待機'}),
           'note':review,'learning':reason+((" ｜ 中断練習の設定 %s → 採用 %s"%(m.get('recipe'),m.get('selected_after'))) if e else '')}
        log(f"進路稽古 #{j+1} {c['scene']}｜Ghost {c['intent']} → NERVA {c['body']}｜{c['learning']}｜ダメ出し：{review}")
        dump(root/'最新のダメ出し.json',dict(step=j+1,**c))
        trace.append((action,status,e))
        return c
    run=await living(a,cycles=len(TEST) if check else 0,visible=not check,continuous=True,embodied=True,
                     accelerated=True,world_base=w,practice_scenes=scenes,practice_live=True,
                     practice_open_stride=True,practice_torso_counter=True,practice_mixed=True,
                     practice_mode='train',practice_progress=assess,practice_class=EncounterCoach)
    if check:
        rows=run['trace']
        dump(root/'検証.json',run)
        assert len(rows)==len(TEST) and all(x["seen"].get("cue") is None for x in rows)
        assert rows[0]['intent']['intent']==rows[2]['intent']['intent']=='approach',trace
        assert rows[0]['body']['world_status']=='path_interrupted' and rows[2]['body']['world_status']=='approached',trace
        assert rows[0]['body']['locomotion']['encounter_stop']['signal_s']>0.50 and rows[0]['body']['locomotion']['distance_advanced_m']>.035,trace
        assert rows[1]['intent']['intent']!='approach' and rows[1]['intent']['object']!='fixture_label',trace
        assert any(x.get('kind')=='person' for x in rows[1]['seen']['visible'])
        print("PASS: 歩行開始後の中断、脇を通る条件での到達、次の知覚と行動選択",flush=True)
if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('--check',action='store_true')
    p.add_argument('path',type=Path,nargs='?',default=ROOT/'進路変化の稽古データ')
    args=p.parse_args()
    try:asyncio.run(main(args.path.resolve(),args.check))
    except KeyboardInterrupt:pass
