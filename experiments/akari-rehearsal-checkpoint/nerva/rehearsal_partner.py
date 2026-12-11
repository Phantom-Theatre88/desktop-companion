"""Bounded, responsive-partner rehearsal and matched outcome check."""
import argparse,asyncio,json,sqlite3
from pathlib import Path
from rehearsal_live import ROOT,log
from rehearsal_replan import scene
from rehearsal_encounter import EncounterCoach
from verify_mixed_frozen import copy
from mocap_stop import setup
from runtime import living
from world_verify import dump
from ghost_clock import wall_ms

SOURCE=None
def public_source(root,resume):
    import sys
    sys.path.insert(0,str(ROOT.parent))
    from run_checkpoint import restore
    a=root/"準備済み仮想稽古"/"actor"
    restore(a)
    if resume:
        rows=json.loads((ROOT.parent/"partner-learned.json").read_text())["ghost_trends"]
        with sqlite3.connect(a/"ghost.sqlite3") as c:
            for kind,scene,n,pos,neg,eff in rows:
                c.execute("INSERT INTO trends VALUES(?,?,?,?,?,?,?,?)",("",kind,scene,n,pos,neg,wall_ms(),eff))
    return a

def stage(name, title, *, need=.35, urgency=.53, delay=0., deadline=1.20):
    return scene(name,"partner-address",1.33,title,delay)+(need,urgency,deadline)
MATCH=stage("partner-check-matched","舞台口｜機材を確認中に手助けを求められる")
PILOT=(
    MATCH,
    stage("partner-storage","倉庫｜同様の手助けを求められる"),
    MATCH,
    stage("partner-patch","接続確認｜相手が急いでいる",need=.91,urgency=.36,delay=-.03),
    stage("partner-cue","次のキュー直前｜作業の確認が急ぎ",need=.40,urgency=.93,delay=.03),
    stage("partner-desk","進行卓｜相手が急いでいる",need=.85,urgency=.46,delay=.09),
)
async def take(root,src,scenes,visible,reset,learn=True,template=None):
    a=root/"同じAKARI";w=root/"舞台"
    copy(src,a)
    if reset:setup(a,w)
    if template:
        with sqlite3.connect(a/"ghost.sqlite3") as c:
            c.execute("INSERT OR REPLACE INTO clock_checkpoint VALUES(1,1,?,?)",(wall_ms(),template))
    w.mkdir(exist_ok=True)
    dump(w/"world-clock.json",dict(version=1,seed=41248,epoch_ms=wall_ms(),beat_ms=60000,
        continuous_training=True,frozen_review=not learn))
    def observe(x):
        d=x.get("replan") or {}
        choice=d.get("decision",{}).get("action","")
        b=x["body"];p=b.get("partner_outcome",{})
        result=p.get("partner")
        names={"keep_goal":"自分の作業を続ける","respond":"相手へ合図する"}
        body_name={"joined_at_rack":"合図を受け、相手が棚に来た","left_for_other_help":"相手は別の人を探しに行った"}
        picked=names.get(choice,"判断なし")
        label=body_name.get(result,"有効な反応なし")
        if result=="joined_at_rack":
            time=p["signal_s"]-d["observation"]["observed_s"]
            issue=f"相手が合図を認識するまで {time:.2f}秒。相手の目線、足と胴体の切り替えの自然さは別判定。"
        elif result=="left_for_other_help":
            urgent=d["observation"]["work_urgency"]>=.70
            if choice=="respond":
                issue="合図が身体から相手まで届かなかった。選択の失敗ではなく、NERVA側のダメ出し。"
            elif urgent and p["task_completed"]:
                issue="相手は離れたが、急ぎの確認を終えた。作業優先が悪いとは判定しない。"
            else:
                issue="続けた結果、手助けする機会がなくなった。次の選択が変わるか比べる。"
        else:issue="休息または未計測。成功や失敗には数えない。"
        c={"scene":scenes[x["step"]][6],"intent":picked,"body":label,"note":issue,
           "learning":"この相手の結果をGhostに保存" if d.get("experience_saved") else "記憶更新なし"}
        log(f"相手と作業 #{x['step']+1}｜{c['scene']}｜{picked} → {label}｜{c['learning']}｜{issue}")
        dump(root/"最後のダメ出し.json",c)
        return c
    result=await living(a,cycles=len(scenes),visible=visible,continuous=True,embodied=True,accelerated=True,world_base=w,
        practice_scenes=scenes,practice_live=True,practice_replan=True,practice_open_stride=True,
        practice_torso_counter=True,practice_mixed=True,practice_mode="train" if learn else "frozen",
        assessment=not learn,practice_progress=observe,practice_class=EncounterCoach,review_hold_s=85 if visible else 0)
    dump(root/"実測.json",result)
    return a,result["trace"]
def observed(x):
    return ((x.get("replan") or {}).get("decision",{}).get("action"),x["body"].get("partner_outcome",{}).get("partner"))
async def main(root,check):
    root.mkdir()
    if not check:
        previous=await take(root/"稽古",SOURCE,PILOT,True,True)
        print("Godotの比較稽古終了。結果を保存。",flush=True)
        return
    # Calibrated transient inputs for a matched test only. The live launch keeps its actual state.
    seed=root/"共通状態";copy(SOURCE,seed);setup(seed,root/"共通状態の舞台")
    with sqlite3.connect(seed/"ghost.sqlite3") as c:
        template=c.execute("SELECT payload FROM clock_checkpoint").fetchone()[0]
    alt=stage("partner-check-practice","稽古｜同様の手助けが発生")
    fresh,r=await take(root/"稽古前",SOURCE,(MATCH,alt),False,False,template=template)
    trained,t=await take(root/"稽古後",fresh,(MATCH,),False,False,learn=False,template=template)
    _,control=await take(root/"対照・経験なし",SOURCE,(MATCH,),False,False,learn=False,template=template)
    assert observed(r[0])==observed(control[0]),(observed(r[0]),observed(control[0]))
    assert observed(r[0])==("keep_goal","left_for_other_help"),observed(r[0])
    assert observed(t[0])==("respond","joined_at_rack"),observed(t[0])
    assert r[0]["replan"]["experience_saved"] and t[0]["body"]["partner_outcome"]["body_signal_observed"]
    assert t[0]["body"]["partner_outcome"]["visible_position"]!=r[0]["body"]["partner_outcome"]["visible_position"]
    assert all(z["seen"]["cue"] is None for z in [r[0],t[0],control[0]])
    dump(root/"比較結果.json",dict(before=observed(r[0]),after=observed(t[0]),control=observed(control[0]),accepted=False))
    print("PASS: 既知の同条件で、経験ありだけが作業継続→相手に応じるへ変化。相手の移動先も分岐。初見・自然さは未判定。",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("--check",action="store_true")
    p.add_argument("--resume-checkpoint",action="store_true",help="restore the published synthetic partner experience")
    a=p.parse_args()
    if a.check and a.resume_checkpoint:p.error("matched check starts before the partner rehearsal")
    SOURCE=public_source(a.path.resolve().with_name(a.path.name+"-input"),a.resume_checkpoint)
    asyncio.run(main(a.path.resolve(),a.check))
