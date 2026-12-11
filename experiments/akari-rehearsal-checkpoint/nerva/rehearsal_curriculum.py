"""Mixed rehearsal with small batches and separate Ghost/body review."""
import argparse,asyncio,json
from pathlib import Path
from rehearsal_live import ROOT,log
from rehearsal_replan import scene
from rehearsal_partner import stage
from rehearsal_encounter import EncounterCoach
from verify_mixed_frozen import copy
from mocap_stop import setup
from runtime import living
from world_verify import dump
from ghost_clock import wall_ms

from rehearsal_partner import public_source
import sqlite3
def initialize(path, resume):
    source=public_source(path,True)
    if resume:
        rows=json.loads((ROOT.parent/"curriculum-learned.json").read_text())["ghost_trends"]
        with sqlite3.connect(source/"ghost.sqlite3") as c:
            for kind,context,n,pos,neg,eff in rows:
                c.execute("INSERT OR REPLACE INTO trends VALUES(?,?,?,?,?,?,?,?)",("",kind,context,n,pos,neg,wall_ms(),eff))
    return source
LESSONS=(
 scene("scope-stage-collection","unfamiliar-scope-unconfirmed",1.32,"観察｜緑でも対象が違う作業札"),
 stage("mixed-loader-help","対人｜作業中に同僚が手助けを求める",need=.86,urgency=.38,delay=.08),
 scene("scope-gel-sort","unfamiliar-scope-verified",1.33,"観察→行動｜同じ緑、担当と対象の合う作業札",.10),
 scene("scope-cancel-during","unfamiliar-scope-withdrawn",1.36,"立て直し｜歩き出した後に担当の指示が取り消される",.09),
 stage("mixed-hard-deadline","対人｜次のキュー直前に手助けを求められる",need=.37,urgency=.93),
 scene("scope-rack-check","unfamiliar-scope-verified",1.26,"観察→行動｜位置が違う札で対象が確認できる",-.11),
 stage("mixed-uncertain-heading","対人｜別の入口から相手が来る",need=.41,urgency=.59,delay=-.09),
)
N={"observe":"観察を続ける","proceed":"自分から進む","retreat":"引き返す","pause":"待って再確認",
   "respond":"相手へ合図","keep_goal":"作業を優先","continue":"維持"}
async def main(root,source,check):
    root.mkdir(parents=True)
    a=root/"同じAKARI";w=root/"舞台"
    copy(source,a)
    setup(a,w) # deliberate training-session start on the copy, not the original
    profile=source/"motor-profile.json"
    if profile.exists():dump(a/"motor-profile.json",json.loads(profile.read_text()))
    dump(w/"world-clock.json",dict(version=1,seed=41248,epoch_ms=wall_ms(),beat_ms=60000,continuous_training=True,scope_debug=check))
    reviews=[]
    def assess(x):
        b=x["body"];d=x.get("replan") or {};dec=d.get("decision",{});choice=dec.get("action")
        p=b.get("partner_outcome",{});m=b.get("scope_outcome",{})
        label="身体の結果なし"
        note="休息・観測なしは成功に数えない。"
        if m:
            f=m["forward_m"];back=m["back_distance_m"]
            label=f"前進 {f*100:.1f}cm／戻り {back*100:.1f}cm"
            if choice=="retreat":
                note="Ghostが前提を撤回。戻りまで実測、接地・重心の自然さは次に別判定。" if back>.12 and abs(m["end_offset_m"])<.07 and m["settled"] else "撤回は出たが身体が十分に戻れない。NERVAに返す。"
            elif choice=="proceed":
                note="確認後に自分から接近。目標に到達。" if m["reached"] else "進むと選んだが、到達を確認できない。"
            else:
                note="似た表示でも対象の照合が取れず、距離を保って観察。" if f<.05 else "確認前の前進があった。学習成功にはしない。"
            if m["guard_intervened"]:note+=" 身体の保護停止が介入。"
        if p:
            joined=p["partner"]=="joined_at_rack"
            label="相手が棚へ来た" if joined else "相手が別の人を探しに行った"
            note=("合図は相手まで届いた。上半身だけでなく全身のつながりは別判定。" if joined else
                  ("自分の急ぎの作業を終えた。相手に応じないことを一律に失敗にしない。" if p["task_completed"] and d["observation"]["work_urgency"]>=.70 else
                   "選択のあとに相手が去った。身体の合図が届いたかと判断の妥当性を分けて再検討。"))
        c={"scene":LESSONS[x["step"]][6],"intent":N.get(choice,"再判断なし"),
           "body":label,"note":note,
           "learning":"結果をGhostへの経験として保存" if d.get("experience_saved") else "この回は経験更新なし"}
        log(f"混合稽古 #{x['step']+1}｜{c['scene']}｜{c['intent']} → {label}｜{c['learning']}｜{note}")
        reviews.append(c)
        dump(root/"最後のダメ出し.json",c)
        return c
    outcome=await living(a,cycles=len(LESSONS),visible=not check,continuous=True,embodied=True,
        accelerated=True,world_base=w,practice_scenes=LESSONS,practice_live=True,practice_replan=True,
        practice_open_stride=True,practice_torso_counter=True,practice_mixed=True,
        practice_mode="train",practice_progress=assess,practice_class=EncounterCoach,review_hold_s=100 if not check else 0)
    dump(root/"稽古結果.json",dict(reviews=reviews,run=outcome,initial_version="broad-curriculum",acceptance=False))
    if check:
        vs=outcome["trace"]
        assert len(vs)==len(LESSONS) and all(x["seen"]["cue"] is None for x in vs)
        def choice(i):return vs[i]["replan"]["decision"]["action"]
        assert choice(0) in {"observe","pause"} and vs[0]["body"]["scope_outcome"]["forward_m"]<.05
        assert choice(2)=="proceed" and vs[2]["body"]["scope_outcome"]["reached"]
        assert choice(3)=="retreat" and vs[3]["body"]["scope_outcome"]["back_distance_m"]>.12
        assert not vs[3]["body"]["scope_outcome"]["guard_intervened"]
        assert abs(vs[3]["body"]["scope_outcome"]["end_offset_m"])<.07,vs[3]["body"]["scope_outcome"]
        assert vs[1]["body"]["partner_outcome"]["partner"]=="joined_at_rack"
        assert vs[4]["body"]["partner_outcome"]["task_completed"]
        print("PASS: 観察、根拠の確認後の接近、自発的な後退、対人と急ぎの作業。教材の動作確認のみ。",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("--source",type=Path)
    p.add_argument("--resume-checkpoint",action="store_true")
    p.add_argument("--check",action="store_true")
    a=p.parse_args()
    source=a.source or initialize(a.path.resolve().with_name(a.path.name+'-input'),a.resume_checkpoint)
    asyncio.run(main(a.path.resolve(),source.resolve(),a.check))
