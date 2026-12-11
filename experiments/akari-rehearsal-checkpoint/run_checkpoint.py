from pathlib import Path
import argparse, asyncio, json, sqlite3
from datetime import datetime
import sys

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT/"nerva"))
from runtime import living
from embodied_ghost import EmbodiedGhost
from ghost_clock import wall_ms
from rehearsal_replan import PILOT, NAMES, BODIES
from rehearsal_encounter import EncounterCoach
from cart_practice import CartPractice
from world_verify import dump

def restore(target):
    target.mkdir(parents=True)
    state=json.loads((ROOT/"learned-checkpoint.json").read_text())
    clock=wall_ms()
    actor=EmbodiedGhost(target/"ghost.sqlite3",at_ms=clock)
    coach=EncounterCoach(actor.memory.db,"train")
    cart=CartPractice(actor.memory.db,"train")
    with actor.memory.db as c:
        for k,s,n,pos,neg,eff in state["ghost_trends"]:
            c.execute("INSERT INTO trends VALUES (?,?,?,?,?,?,?,?)",("",k,s,n,pos,neg,clock,eff))
        for i,r in enumerate(state["nerve_practice"]):
            c.execute("INSERT INTO nerve_practice VALUES (?,?,?,?,?,?,?,?)",(r[0],f"nerva-{i}",*r[1:]))
        for i,r in enumerate(state["cart_practice"]):
            c.execute("INSERT INTO cart_practice_v1 VALUES (?,?,?,?,?,?,?)",(f"cart-{i}",*r))
        for i,r in enumerate(state["encounter_practice"]):
            c.execute("INSERT INTO encounter_practice VALUES (?,?,?,?,?,?)",(f"encounter-{i}",*r))
    # A portable checkpoint excludes the source person's live episode and clock.
    # An awake start is explicitly a laboratory starting condition.
    rt=actor.runtime
    rt.curiosity=.80;rt.comfort=.70;rt.boredom=.08;rt.sleepiness=.12
    actor.advance(0)
    actor.checkpoint(at_ms=clock)
    actor.memory.close()
    dump(target/"motor-profile.json",state["body_profile"])
    return state

async def run(root,headless):
    a=root/"actor";w=root/"stage"
    state=restore(a)
    w.mkdir()
    dump(w/"world-clock.json",{"version":1,"seed":41248,"epoch_ms":wall_ms(),
                              "beat_ms":60000,"continuous_training":True,"frozen_review":True})
    def note(x):
        choice=(x.get("replan") or {}).get("decision",{}).get("action")
        m=x["body"]["world_status"]
        print(f"#{x['step']+1} {PILOT[x['step']][6]} | {x['intent']['intent']}→{choice or '–'} | {m}",flush=True)
        return {"scene":PILOT[x["step"]][6],"intent":NAMES.get(choice,choice or "変更なし"),
                "body":BODIES.get(m,m),"learning":"凍結済みの学習状態を復元","note":"動作確認。初見・自然さの合否とは別。"}
    result=await living(a,cycles=len(PILOT),visible=not headless,continuous=True,embodied=True,assessment=True,
        accelerated=True,world_base=w,practice_scenes=PILOT,practice_live=True,practice_replan=True,
        practice_open_stride=True,practice_torso_counter=True,practice_mixed=True,
        practice_mode="frozen",practice_progress=note,practice_class=EncounterCoach)
    assert result["steps"]==len(PILOT) and result["trace"][0]["replan"]["decision"]["action"]=="yield"
    with sqlite3.connect(a/"ghost.sqlite3") as c:
        assert c.execute("SELECT SUM(count) FROM trends WHERE kind LIKE 'live_choice:%'").fetchone()[0]==10
        for name in ("nerve_practice","cart_practice","encounter_practice"):
            actual="cart_practice_v1" if name=="cart_practice" else name
            assert c.execute(f"SELECT COUNT(*) FROM {actual}").fetchone()[0]==len(state[name])
    dump(root/"report.json",result)
    print("OK: 実動作6テイク。Ghost傾向10件、NERVA学習データを変更せず復元。")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--headless",action="store_true")
    p.add_argument("--output",type=Path)
    args=p.parse_args()
    path=(args.output or ROOT/"local-runs"/datetime.now().strftime("%Y%m%d-%H%M%S-%f")).resolve()
    asyncio.run(run(path,args.headless))
