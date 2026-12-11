"""Run the public local AKARI runtime, with no personal memory or credentials."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse, asyncio, json
from datetime import datetime
import run_checkpoint as previous
from ghost_clock import wall_ms
from rehearsal_director_course import Lesson, main

ROOT=Path(__file__).resolve().parent

def restore_runtime(out):
    previous.restore(out)
    current=json.loads((ROOT/"akari-runtime-state.json").read_text())
    actor=previous.EmbodiedGhost(out/"ghost.sqlite3")
    clock=wall_ms()
    Lesson(actor.memory.db)
    with actor.memory.db as db:
        for kind,situation,count,pos,neg,effect in current["ghost_world_trends"]:
            db.execute("INSERT OR REPLACE INTO trends VALUES (?,?,?,?,?,?,?,?)",
                       ("",kind,situation,count,pos,neg,clock,effect))
        for idx,(candidate,extra,ok) in enumerate(current["nerva_rehearsal_samples"]):
            db.execute("INSERT INTO course_spacing_v1 VALUES (?,?,?,?,?,?)",
                       (f"public-rehearsal-{idx}",candidate,extra,ok,"",""))
    actor.memory.close()
    previous.dump(out/"motor-profile.json",current["nerva_body_profile"])

async def run(path,headless,check,varied):
    with TemporaryDirectory(prefix="akari-public-seed-") as tmp:
        seed=Path(tmp)/"actor"
        restore_runtime(seed)
        if check:
            with previous.sqlite3.connect(seed/"ghost.sqlite3") as db:
                print("Ghost tendencies:",db.execute("SELECT SUM(count) FROM trends WHERE kind LIKE 'closed_route:%'").fetchone()[0])
                print("NERVA feedback samples:",db.execute("SELECT COUNT(*) FROM course_spacing_v1").fetchone()[0])
            return
        settings=json.loads((ROOT/"nerva"/("AKARI心の調光盤・稽古条件.json" if varied else "AKARI稽古・条件設定.json")).read_text())
        await main(path,headless,127,False,settings,varied=varied,source=seed)

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--headless",action="store_true")
    p.add_argument("--check-state",action="store_true")
    p.add_argument("--varied",action="store_true")
    p.add_argument("--output",type=Path)
    a=p.parse_args()
    path=(a.output or ROOT/"local-runs"/datetime.now().strftime("akari-%Y%m%d-%H%M%S-%f")).resolve()
    asyncio.run(run(path,a.headless,a.check_state,a.varied))
