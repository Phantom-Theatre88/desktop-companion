"""Mac local, bounded rehearsal: new observation within the same take."""
import argparse,asyncio,itertools,json,time
from pathlib import Path
from rehearsal_live import ROOT,BASE,log
from rehearsal_encounter import pair,EncounterCoach
from verify_mixed_frozen import copy
from mocap_stop import setup
from runtime import living
from world_verify import dump
from ghost_clock import wall_ms

SOURCE=ROOT/"進路変化の稽古データ"/"同じAKARI"
def scene(room,mode,z,label,variation=0.):
    return pair(room,mode,z,label)[0]+(variation,)
PILOT=(
   scene("wing-crossover","cross",1.34,"袖の横断通路｜移動中に人が進路を横切る"),
   scene("check-stage-door","pass",1.33,"舞台口｜人は脇へ抜ける"),
   scene("notes-corner","pass-address",1.29,"進行卓の横｜作業中に人から声がかかる"),
   scene("prop-check","solo",1.23,"小道具確認｜誰も来ない"),
   scene("prop-aisle","cross-late",1.36,"大道具通路｜反対側から遅れて人が入る"),
   scene("crossover-desk","pass-address",1.32,"連絡卓｜別の位置から声がかかる",.11),
)
EXAM=(
   scene("exam-loading-door","cross-late",1.31,"初見｜搬入口の斜め奥から人が出る",-.09),
   scene("exam-foyer-column","pass",1.28,"初見｜柱の脇を人が通る",.14),
   scene("exam-locker-entry","pass-address",1.35,"初見｜違う位置から声がかかる",.16),
)
NAMES={"wait":"待機","inspect":"観察","approach":"近づく","yield":"譲る","keep_goal":"目的を続ける","respond":"相手に応じる","continue":"変えない","sleep":"休息","drowsy":"眠気"}
BODIES={"idle":"待機","observed":"観察した","path_interrupted":"移動を中断","approached":"到達","occluded":"対象が見えない","not_aligned":"対象へ向き切れない"}
async def main(root,mode):
    root.mkdir(parents=True)
    actor=root/"同じAKARI"; world=root/"舞台"
    check=mode=="check"
    copy(BASE if check else SOURCE,actor)
    if check:setup(actor,world)
    world.mkdir(exist_ok=True)
    dump(world/"world-clock.json",{"version":1,"seed":41248,"epoch_ms":wall_ms(),"beat_ms":60000,"continuous_training":True})
    scenes=PILOT if check else (*PILOT,*tuple(reversed(PILOT)),*(row[:-1]+(.07,) for row in PILOT))
    last=0
    valid=0
    def review(x):
        nonlocal last,valid
        b=x["body"]; st=b["world_status"]
        d=x.get("replan") or {}
        event=d.get("observation",{}); choice=d.get("decision",{}).get("action","")
        e=b.get("revision_readback",{})
        j=x["step"]+1
        if e:
            delay=round(1000*(e["applied_s"]-e["observed_s"]))
            obs="声がかかった" if event["addressed"] else ("人が進路に入った" if event["path"]=="occupied" else "人は脇を通った")
            desc=obs+" → "+NAMES.get(choice,choice)
            if choice=="respond":
                obs_good=e["nod_rad"]>.075 and e["look_error_rad"]<.30
                issue=f"応答後、頭の角度変化 {e['nod_rad']*57.3:.1f}°、視線方向の誤差 {e['look_error_rad']*57.3:.1f}°。"+("実測条件内。自然さは別判定。" if obs_good else "相手への向きか、うなずきが足りない。")
            elif choice=="yield" and b.get("locomotion",{}).get("encounter_stop"):
                motion=b["locomotion"]["encounter_stop"]
                issue=f"進路検知から停止まで {motion['stop_s']:.2f}秒、前進 {100*motion['extra_m']:.1f}cm。接地と止まり方を分けて見る。"
            elif st=="approached":
                issue="進路が空く条件で目的を維持して到達。停止の学習と混ぜない。"
            else:
                issue="判断は受信したが、評価できる全身の動きは未発生。"
        else:
            delay=None
            desc="新しい観測なし"
            issue="新しい観測・再判断なし。学習の成功回数に入れない。"
        if d.get("experience_saved"):last=j;valid+=1
        c={"scene":scenes[x["step"]][6],"intent":NAMES.get(x["intent"]["intent"],x["intent"]["intent"])+" ／ "+desc,
           "body":BODIES.get(st,st),"learning":("結果をGhostの経験に保存" if d.get("experience_saved") else "学習の有効試行に含めない")+
           (f"｜判断を同一実演中に反映 ({delay}ms)" if delay is not None else ""),"note":issue}
        log(f"途中判断 #{j}｜{c['scene']}｜{c['intent']} → {c['body']}｜{c['learning']}｜ダメ出し：{issue}")
        dump(root/"最新のダメ出し.json",dict(step=j,**c))
        if not check and j-last>=6:
            (actor/"STOP").touch()
            log("途中判断｜6テイク連続で評価材料なし。場面の組み直しが必要なため、この稽古を打ち切る。")
        return c
    result=await living(actor,cycles=len(scenes),visible=not check,continuous=True,embodied=True,
                       accelerated=True,world_base=world,practice_scenes=scenes,practice_live=True,practice_replan=True,
                       practice_open_stride=True,practice_torso_counter=True,practice_mixed=True,
                       practice_mode="train",practice_progress=review,practice_class=EncounterCoach)
    (actor/"STOP").unlink(missing_ok=True)
    dump(root/"結果.json",result)
    if check:
        r=result["trace"]
        for i,choice in ((0,"yield"),(1,"keep_goal"),(2,"respond")):
            a=r[i]; d=a["replan"]; b=a["body"]["revision_readback"]
            assert d and b["action"]==choice,(i,d,b)
            assert b["observed_s"]>0.3 and b["applied_s"]>=b["observed_s"] and a["seen"]["cue"] is None,(i,b)
        assert r[0]["body"]["world_status"]=="path_interrupted" and r[1]["body"]["world_status"]=="approached"
        assert r[2]["body"]["revision_readback"]["nod_rad"]>.075
        print("PASS：同じテイクで進路横断・脇通過・呼びかけをGhostが再判断し、NERVAで実測",flush=True)
    else:
        log(f"途中判断の稽古終了｜{result['steps']}テイク／Ghostが結果を経験として保存した有効試行 {valid}件。初見および自然さは未判定。")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--check",action="store_true")
    p.add_argument("path",type=Path)
    a=p.parse_args()
    asyncio.run(main(a.path.resolve(),"check" if a.check else "live"))
