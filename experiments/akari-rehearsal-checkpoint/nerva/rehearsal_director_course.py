"""Local directorial rehearsal: measured notes, varied scenes, delayed unprompted revisit."""
import argparse,asyncio,json,random,sqlite3
from pathlib import Path
from rehearsal_live import ROOT,log
from rehearsal_replan import scene,BODIES
from rehearsal_partner import stage
from rehearsal_encounter import EncounterCoach
from rehearsal_brain_thought import JP
SOURCE=ROOT/'観察・対人・復帰の稽古-232127'/'同じAKARI'
from verify_mixed_frozen import copy
from embodied_ghost import EmbodiedGhost
from brain_thought_local import BrainEngine
from ghost_clock import wall_ms
from world_verify import dump
from runtime import living

LIMIT_M=.07  # Explicit exercise rubric, not a real-person safety clearance.
N={"approach":"近づく","inspect":"観察","wait":"待つ","acknowledge":"応じる","sleep":"休む","drowsy":"眠気で休む","yield":"譲る","keep_goal":"続ける","observe":"観察","pause":"様子を見る","proceed":"進む","retreat":"引き返す","respond":"応じる"}
GAITS={0:[.38,.19,.48],1:[.33,.16,.50],2:[.35,.17,.47]}

def cross(name,title,side,delay,depth,rate,z):
    observation={"crossing":{"side":side,"delay":delay,"depth":depth,"rate":rate}}
    return scene(name,"cross-coupled",z,title)+(observation,)

def course(seed):
    r=random.Random(seed)
    s=1 if r.getrandbits(1) else -1
    return (
      ("lesson",cross("practice-wing","袖の通路｜反対側へ歩く人",s,.22,.80,.23,1.35)),
      ("lesson",cross("practice-gallery","倉庫の通路｜近い側を横切る人",s,.26,.78,.24,1.33)),
      ("interlude",stage("practice-deadline","作業｜自分のキュー直前に手助けを求められる",need=.38,urgency=.94)+({"source_verified":True},)),
      ("interlude",scene("practice-evidence","unfamiliar-scope-unconfirmed",1.32,"確認｜似た札だが対象と担当が違う")),
      ("interlude",stage("practice-shelf","対人｜余裕があるときに同僚から声がかかる",need=.89,urgency=.34)+({"source_verified":True},)),
      ("recall",cross("practice-unseen-passage","搬入口の奥｜別側から人が斜めに通る",-s,.36,.90,.27,1.32)),
    )

def varied_course(seed):
    s=1 if random.Random(seed).getrandbits(1) else -1
    notes=lambda descriptor: descriptor+({"source_verified":True},)
    return (
        ("lesson",cross("heart-wing","舞台袖｜人が進路を横切る",s,.28,.83,.22,1.35)),
        ("interlude",notes(stage("heart-call-ready","進行卓｜余裕があるときに同僚が呼ぶ",need=.79,urgency=.40))),
        ("interlude",scene("heart-unfamiliar","unfamiliar-scope-unconfirmed",1.30,"見慣れない機材｜緑の札と対象が一致しない")),
        ("interlude",notes(stage("heart-call-tired","進行卓｜疲労時に同じ呼びかけ",need=.79,urgency=.40))),
        ("interlude",scene("heart-quiet","solo",1.31,"小道具置場｜静か。微かな匂いだけがある")),
        ("interlude",notes(stage("heart-urgent","舞台口｜急ぎの確認中に呼ばれる",need=.42,urgency=.91,delay=.03))),
        ("interlude",scene("heart-revoked","unfamiliar-scope-withdrawn",1.33,"資材口｜近づく途中で担当の札が撤回される")),
        ("recall",cross("heart-unseen-dock","初見の搬入口｜反対の側から人が出る",-s,.38,.91,.26,1.33)),
    )

def route_result(body):
    rows=body.get("revision_readback",{}).get("same_scene",[])
    i=next((i for i,x in enumerate(rows) if x["observed"]["path"]=="occupied" and x["observed"]["body"]["stance"]=="stepping"),None)
    if i is None:return None
    first=rows[i]["observed"]
    end=next((x["observed"] for x in rows[i+1:] if x["observed"]["path"]=="clear"),None)
    if end is None:return None
    # Measure physical hip displacement while the obstruction was observed; include recorded subframes.
    trace=body.get("locomotion",{}).get("trace",[])
    window=[z["hip_z"] for z in trace if first["observed_s"]<=z["t"]<=end["observed_s"]]
    after_stop=any(x["observed"]["body"]["stance"]=="settled" for x in rows[i+1:] if x["observed"]["observed_s"]<=end["observed_s"])
    restart=any(x.get("received",{}).get("action")=="keep_goal" and x["observed"]["path"]=="clear" for x in rows[i+1:])
    if not window or not after_stop:return None
    over=max(0.,max(window+[end["body"]["z_m"]])-first["body"]["z_m"])
    reached=body["world_status"]=="approached"
    return dict(stop_advance_m=round(over,4),restarted=restart,reached=reached,
                stable=bool(body.get("constraints_ok")),goal=bool(restart and reached and body.get("constraints_ok")))

class Lesson:
    def __init__(self,db):
        self.db=db
        with db:db.execute("""create table if not exists course_spacing_v1(
          trial text primary key, candidate integer not null, extra real not null, route_ok integer not null,
          issue text not null, evidence text not null)""")
    def rows(self):
        return self.db.execute("select candidate,extra,route_ok from course_spacing_v1").fetchall()
    def choice(self,lock):
        rows=self.rows()
        scores={i:[(x,ok) for k,x,ok in rows if k==i] for i in GAITS}
        bad_ref=any(x>LIMIT_M or not ok for x,ok in scores[0])
        if not lock and bad_ref:
            for i in (1,2):
                if not scores[i]:return i
        eligible=[(sum(x for x,_ in a)/len(a),i) for i,a in scores.items() if a and all(ok for _,ok in a)]
        return min(eligible,default=(9.,0))[1]

async def main(root,headless,seed,resume,inputs=None,varied=False,heart_gate=False,source=None,body_loop_check=False):
    root.mkdir(parents=True,exist_ok=resume)
    names=varied_course(seed) if varied else course(seed)
    if body_loop_check:
        names=(names[0],("interlude",scene("heart-uninterrupted","solo",1.34,"基準｜障害のない接近・到着")))
    scenes=tuple(s for _,s in names)
    plans=[dict(role=role,place=s[8],condition=s[6],world=s[-1] if isinstance(s[-1],dict) else {}) for role,s in names]
    profile=root/"稽古入力.json"
    if resume and profile.is_file():inputs=json.loads(profile.read_text())
    if inputs is not None and not resume:dump(profile,inputs)
    progress=root/"ダメ出しと再確認.jsonl"
    earlier=[]
    if resume:
        assert json.loads((root/"演出側の計画.json").read_text())==plans,"演出側の計画が変わった"
        if progress.exists():earlier=[json.loads(x) for x in progress.read_text().splitlines()]
        assert [x["take"] for x in earlier]==list(range(1,1+len(earlier)))
    else:dump(root/"演出側の計画.json",plans)
    offset=len(earlier)
    if offset>=len(scenes):
        print("この稽古は完了済み。結果を保持しています。",flush=True);return
    print(f"完了分 {offset}景を維持し、第{offset+1}景から稽古",flush=True)
    actor=root/"同じAKARI"; world=root/"舞台"
    src=SOURCE
    for marker,prefix in (("演出稽古・継続元.json",("演出稽古-","心の調光盤-")),("三者往復・継続元.json","三者往復-")):
        saved=ROOT/marker
        if not saved.exists():continue
        folder=json.loads(saved.read_text()).get("folder","")
        candidate=ROOT/folder/"同じAKARI"
        if folder and Path(folder).name==folder and folder.startswith(prefix) and (candidate/"ghost.sqlite3").is_file():
            src=candidate
            break
    if not resume:
        if source is not None:src=source
        copy(src,actor)
        shutil_profile=json.loads((src/"motor-profile.json").read_text())
        dump(actor/"motor-profile.json",{**shutil_profile,"learning":True})
    else:
        assert (actor/"ghost.sqlite3").is_file(),"再開元がない"
    tick=wall_ms();g=EmbodiedGhost(actor/"ghost.sqlite3",at_ms=tick)
    rt=g.runtime
    rested_entry=inputs is None or (not resume and inputs.get("opening")=="rested")
    if rested_entry and (rt.action in ("sleep","drowsy") or rt.sleepiness>=.28):
        rt.action="idle";rt.sleep_started_ms=None;rt.sleepiness=.18
        rt.last_sleepiness_ms=rt.last_meaningful_ms=rt.elapsed_ms
    g.checkpoint(at_ms=tick);g.memory.close()
    world.mkdir(exist_ok=resume)
    dump(world/"world-clock.json",dict(version=1,seed=41248,epoch_ms=tick,beat_ms=60000,continuous_training=True,
        brain_learning=True,thought_experiment=True,coached_course=True,coached_offset=offset,measure_arms=True))
    state={"lock":offset>=len(scenes)-1,"instructor":None}
    # Body control sees familiar environment affordances and prior measured feedback, not the hidden recall label.
    route_rooms={s[8] for _,s in names if isinstance(s[-1],dict) and "crossing" in s[-1]}
    class CoachingNerva(EncounterCoach):
        def __init__(self,db,mode,version=None):
            super().__init__(db,mode,version)
            self.lesson=Lesson(db);state["instructor"]=self.lesson
        def propose(self,seen,reply):
            plan=super().propose(seen,reply)
            if not plan or seen["place"] not in route_rooms:return plan
            k=self.lesson.choice(state["lock"])
            return {**plan,"course_candidate":k,"settings":{**plan["settings"],"gait":GAITS[k]}}
        def accept(self,plan,body,uid):
            # A long stop-and-restart scene is not a straight braking-only training clip.
            if plan and "course_candidate" in plan:return {"state":"course_evidence",**plan}
            return super().accept(plan,body,uid)
    review_rows=list(earlier)
    def director(x):
        j=offset+x["step"];role,s=names[j];b=x["body"];p=x["movement_practice"]
        is_route=s[8] in route_rooms
        rr=route_result(b) if is_route else None
        ex=x.get("exchanges") or ([x["replan"]] if x.get("replan") else [])
        brain_ok=sum(bool((z.get("brain_assessment") or {}).get("model_priority")) for z in ex)
        motion_choice=" → ".join(N.get(z["decision"]["action"],z["decision"]["action"]) for z in ex)
        if not motion_choice:
            initial=x["intent"]["intent"]
            motion_choice=N.get(initial,initial)
        initial_brain=x.get("initial_brain") or {}
        final_brain=JP.get((ex[-1].get("brain_assessment") or {}).get("priority"),"観測の更新") if ex else JP.get(initial_brain.get("priority"),"判断記録なし")
        description=BODIES.get(b["world_status"],b["world_status"])
        verdict="未判定"; complaint=""; feedback_saved=False
        if rr and brain_ok:
            mm=rr["stop_advance_m"]*100
            description=f"進路をふさがれてから {mm:.1f}cm 前進／再開 {'あり' if rr['restarted'] else 'なし'}"
            verdict=("この条件の計測基準内" if rr["goal"] and rr["stop_advance_m"]<=LIMIT_M else "この条件の計測基準外")
            complaint=(f"相手を確認してから {mm:.1f}cm 進んだ。目安は {LIMIT_M*100:.0f}cm 以内。" if rr["stop_advance_m"]>LIMIT_M else "進路が空くまでの前進量は基準内。")
            if not rr["goal"]:complaint+=" 空いたあとの再開・到達は確認できなかった。"
            k=p.get("course_candidate")
            if role=="lesson" and k in GAITS:
                db=state["instructor"].db
                with db:
                    cur=db.execute("insert or ignore into course_spacing_v1 values(?,?,?,?,?,?)",
                        (x["run"]+"-"+str(j),k,rr["stop_advance_m"],int(rr["goal"]),complaint,json.dumps(rr)))
                feedback_saved=cur.rowcount==1
        elif is_route:complaint="歩行中の接近・停止・通過の一部が測れず、良否や学習に数えない。"
        elif b.get("partner_outcome"):
            q=b["partner_outcome"]; description=("相手が棚に来た" if q["partner"]=="joined_at_rack" else "相手が別の人を探した")
            if (ex[-1]["decision"]["action"] if ex else "")=="respond" and not q.get("body_signal_observed"):
                complaint="応じる選択は出たが、身体の合図が相手に届かなかった。"
            elif q.get("body_signal_observed"):complaint="動きが相手に届き、相手も動いた。うなずきだけで全身の自然さは合格にしない。"
            elif q.get("task_completed"):complaint="急ぎの作業は終わった。相手には事情が伝わったか見えない。"
            else:complaint="相手が去ったあと、作業の完了も身体の合図も確認できなかった。"
        else:
            sc=b.get("scope_outcome") or {}
            description=f"照合前の前進 {100*sc.get('forward_m',0):.1f}cm" if sc else description
            if sc:
                complaint="対象が確認できない間に身体が進みすぎなかったかを確認。"
            elif b["world_status"] in {"approached","observed","acknowledged"}:
                complaint="選択した結果を実測。どの感覚や内面がその選択を変えたかは、この一場面では判定しない。"
            else:
                complaint="選択と身体に十分な結果が出ていない。"
        old=state["instructor"].choice(False)
        if j==len(scenes)-2:state["lock"]=True
        view=dict(scene=s[6],intent=f"Brain {final_brain} ｜ Ghost {motion_choice or '表れず'}",body=description,
            learning=(("指摘なしで再確認した結果：" + verdict) if role=="recall" else
                      ("NERVAへ指摘を保存" if feedback_saved else "ダメ出しを表示")),
            note=complaint)
        row=dict(take=j+1,role=role,scene=s[8],view=view,measurement=rr,brain_observations=brain_ok,body_setting=p.get("course_candidate"),
                 next_setting=old,teacher_feedback_written=feedback_saved,
                 ghost_outcomes=sum(bool(z.get("experience_saved")) for z in ex))
        review_rows.append(row)
        with progress.open("a") as stream:stream.write(json.dumps(row,ensure_ascii=False)+"\n")
        dump(root/"最新のダメ出し.json",row)
        if (not headless and root.parent==ROOT and role=="recall" and brain_ok
                and sum(q["teacher_feedback_written"] for q in review_rows)>=1):
            dump(ROOT/"演出稽古・継続元.json",dict(folder=root.name,run=x["run"],take=j+1,recall_verified=bool(rr)))
        log(f"演出稽古 #{j+1}｜{view['scene']}｜{view['intent']}｜{description}｜{view['learning']}｜{complaint}")
        return view
    with BrainEngine(root/"ローカルBrain診断.log") as brain:
        result=await living(actor,cycles=len(scenes)-offset,visible=not headless,continuous=True,embodied=True,
            practice_open_stride=True,practice_torso_counter=True,practice_mixed=True,accelerated=True,
            world_base=world,practice_scenes=scenes[offset:],practice_live=True,practice_replan=True,practice_mode="train",
            practice_progress=director,practice_class=CoachingNerva,brain_thought=brain,coupled=True,
            review_hold_s=180 if not headless else 0,rehearsal_inputs=inputs,heart_gate=heart_gate and not headless)
    dump(root/"終了結果.json",dict(rows=review_rows,run=result["run"],global_acceptance=False))
if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("path",type=Path);p.add_argument("--headless",action="store_true");p.add_argument("--seed",type=int,default=127)
    p.add_argument("--resume",action="store_true")
    p.add_argument("--inputs",type=Path)
    p.add_argument("--varied",action="store_true")
    p.add_argument("--heart-gate",action="store_true")
    p.add_argument("--source",type=Path)
    p.add_argument("--body-loop-check",action="store_true")
    a=p.parse_args()
    asyncio.run(main(a.path.resolve(),a.headless,a.seed,a.resume,json.loads(a.inputs.read_text()) if a.inputs else None,a.varied,a.heart_gate,a.source,a.body_loop_check))
