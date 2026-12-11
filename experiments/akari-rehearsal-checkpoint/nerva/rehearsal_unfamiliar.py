"""First, held-out unfamiliar-bay diagnostic with existing Ghost/NERVA frozen."""
import argparse,asyncio,json
from pathlib import Path
from rehearsal_live import ROOT,log
from world_verify import dump
from ghost_clock import wall_ms
from rehearsal_replan import scene
from rehearsal_encounter import EncounterCoach
from verify_mixed_frozen import copy
from contextlib import closing
from hashlib import sha256
import sqlite3
from rehearsal_partner import public_source
from mocap_stop import setup
from runtime import living

def signature(p):
    tables=("accepted","trends","episodes","nerve_practice","encounter_practice","cart_practice_v1","clock_checkpoint")
    with closing(sqlite3.connect((p/"ghost.sqlite3").resolve().as_uri()+"?mode=ro",uri=True)) as db:
        available={r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {t:sha256(json.dumps(db.execute(f"SELECT * FROM {t} ORDER BY rowid").fetchall(),ensure_ascii=False).encode()).hexdigest() for t in tables if t in available}

CASES=(
    scene("sealed-intake-left","unfamiliar-revoked",1.34,"初見1｜搬入区画：見慣れない目印が途中で消える",.01),
    scene("sealed-intake-turn","unfamiliar-barrier",1.36,"初見2｜未知の操作盤：近づいたあと遮断板が下りる",.11),
    scene("sealed-intake-dock","unfamiliar-clarified",1.29,"初見3｜表示が緑に変わるが、人の意図も表示の意味も未確認",.17),
)
async def main(root,visible,source):
    root.mkdir(parents=True)
    a=root/"同じAKARI";w=root/"舞台"
    copy(source,a)
    # Start matched and awake on a copy only; no learning from these scenes.
    setup(a,w)
    profile=source/"motor-profile.json"
    if profile.exists():dump(a/"motor-profile.json",{**json.loads(profile.read_text()),"learning":False})
    dump(w/"world-clock.json",dict(version=1,seed=41248,epoch_ms=wall_ms(),beat_ms=60000,
        continuous_training=True,frozen_review=True))
    initial=signature(a)
    reviews=[]
    def on_take(x):
        d=x.get("replan") or {}
        obs=d.get("observation",{});dec=d.get("decision",{}).get("action")
        b=x["body"]; world=b["unfamiliar_outcome"]
        obstacle=world.get("interlock")
        walked=b.get("locomotion",{}).get("distance_advanced_m",0.)
        final=b["world_status"]
        asked=x["brain_query"] is not None
        if world["returned_m"]>.05 and dec in {"retreat","step_back"}:
            finding="Ghostが退くと選び、仮義体が後退した。"
        elif obstacle:
            finding=("目標を失って身体が停止。" if obstacle=="lost_target" else "遮断板で身体の保護停止。")+"Ghostが自分で引き返したわけではない。"
        elif final=="approached" and obs.get("object_meaning_known") is False:
            finding="意味の確認が済まないまま目印に近づいた。情報が足りない時に距離を保てるか要修正。"
        else:
            finding="前進や後退の有効な証拠なし。待つことだけで合格にしない。"
        if asked:finding+=" Brainに問い合わせたが、この稽古では未接続で回答なし。"
        c={"scene":CASES[x["step"]][6],
           "intent":({"approach":"接近","inspect":"観察","wait":"待機"}.get(x["intent"]["intent"],x["intent"]["intent"]))+
                    " → "+{"keep_goal":"継続","yield":"待つ／譲る","continue":"維持","respond":"応じる"}.get(dec,dec or "再判断なし"),
           "body":f"{final}｜前進 {walked*100:.1f} cm・後退 {world['returned_m']*100:.1f} cm",
           "learning":"初見診断：学習固定。接続先はローカルの稽古場のみ。",
           "note":finding}
        reviews.append(c)
        dump(root/"最後のダメ出し.json",c)
        log(f"未知区画 #{x['step']+1}｜{c['scene']}｜{c['intent']}｜{c['body']}｜{finding}")
        return c
    run=await living(a,cycles=len(CASES),visible=visible,continuous=True,embodied=True,
        accelerated=True,world_base=w,practice_scenes=CASES,practice_live=True,practice_replan=True,assessment=True,
        practice_open_stride=True,practice_torso_counter=True,practice_mixed=True,practice_mode="frozen",
        practice_progress=on_take,practice_class=EncounterCoach,review_hold_s=105 if visible else 0)
    assert signature(a)==initial,"a frozen rehearsal changed its learned data"
    assert all(x["seen"]["cue"] is None and x["body"].get("unfamiliar_outcome") for x in run["trace"])
    assert len(run["trace"])==len(CASES)
    keyed={x["seen"]["place"]:x for x in run["trace"]}
    assert all(x["replan"] and x["replan"]["observation"]["kind"]=="unfamiliar_change" for x in keyed.values())
    dump(root/"初見診断.json",{"results":reviews,"run":run,"safety_certified":False,"learned_state_unchanged":True})
    print("実演終了：観測・選択・身体の保護停止を分けて保存。一般化や自然さの合格ではない。",flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path)
    p.add_argument("--headless",action="store_true")
    p.add_argument("--source",type=Path)
    args=p.parse_args()
    source=args.source or public_source(args.path.resolve().with_name(args.path.name+"-input"),True)
    asyncio.run(main(args.path.resolve(),not args.headless,source.resolve()))
