"""Mac-local evolving Ghost, independent WORLD, real Godot skeleton, optional Brain peer."""
import argparse, asyncio, fcntl, json, os, secrets, time
from pathlib import Path
import sys, signal
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"Ghost-Memory-Lab"))
from character_port import CharacterPort
from motor_practice import MotorPractice
from cart_practice import CartPractice
from speech_local import prepare as prepare_speech
from brain_boundary import BrainPort,canonical,wall
from ghost_goals import GoalGhost
from embodied_ghost import EmbodiedGhost
from world_verify import BASE,GODOT,dump
from world_clock import open_world
from rehearsal_conditions import RehearsalInput

HERE=Path(__file__).resolve().parent
STOP='STOP'
async def incoming(app, file, matching, deadline=13.):
    limit=time.monotonic()+deadline
    while time.monotonic()<limit and app.returncode is None:
        if file.is_file():
            state=json.loads(file.read_text())
            if matching(state):return state
        await asyncio.sleep(.025)
    raise TimeoutError(f'Godot did not produce {file.name} within the window')
def trace_app(db, run, step, data, delivered):
    with db:
        db.execute('INSERT INTO live_trace(run,step,data) VALUES(?,?,?)',(run,step,json.dumps(data,ensure_ascii=False)))
        db.execute('DELETE FROM live_trace WHERE id IN (SELECT id FROM live_trace ORDER BY id DESC LIMIT -1 OFFSET 192)')
        db.executemany("UPDATE brain_exchange SET state='delivered' WHERE id=? AND state='answered'",[(x,) for x in delivered])
def ask_when_needed(ghost,brain,seen,stamp):
    # Perception may disclose an object without disclosing its meaning; no hidden WORLD state.
    if ghost.runtime.curiosity<.49 or ghost.runtime.action in ('drowsy','sleep'):return None
    for thing in seen['visible']:
        if thing.get('meaning_unknown'):
            subject=seen['place']+'/'+thing['id']
            label=thing['id']
            return brain.ask(subject,f'稽古場の観測で {label} が見えた。今ある観察だけで意味が分かるか。根拠と不明点を分けて教えて。')
    return None
async def living(folder,*,cycles=0,visible=False,control=None,accelerated=False,capture=False,continuous=False,world_base=None,embodied=False,mouth_review=False,speech_cut_after=None,practice_mode="off",practice_demo=False,practice_scenes=None,practice_progress=None,practice_feet_view=False,practice_target=None,practice_jointed_arms=False,practice_open_stride=False,practice_torso_counter=False,practice_mixed=False,practice_class=MotorPractice,practice_live=False,practice_replan=False,assessment=False,review_hold_s=0,brain_thought=None,coupled=False,rehearsal_inputs=None,heart_gate=False):
    folder.mkdir(mode=0o700,parents=True,exist_ok=True)
    mutex=(folder/'session.lock').open('a')
    try:fcntl.flock(mutex,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:raise RuntimeError('このデータで別のGhostが稼働中')
    run=secrets.token_hex(7)
    interactive=visible and continuous and not cycles and not capture and not practice_live
    ipc=folder/('stage' if interactive else 'world-'+run)
    ipc.mkdir(mode=0o700,exist_ok=interactive)
    if mouth_review:(ipc/'mouth-review').touch()
    if rehearsal_inputs is not None:(ipc/'heart-hud').touch()
    if heart_gate:(ipc/'heart-gate').touch()
    if practice_demo:
        (ipc/'practice-demo').touch()
        if practice_feet_view:(ipc/'feet-demo').touch()
    if practice_scenes:
        dump(ipc/'practice-scenes.json',{'rounds':practice_target or cycles,'scenes':practice_scenes,'feet_view':practice_feet_view,'jointed_arms':practice_jointed_arms or practice_open_stride,'open_stride':practice_open_stride,'torso_counter':practice_torso_counter,'mixed':practice_mixed,'replan':practice_replan})
    screen=folder/'screen.pid'
    prior_pid=None
    if interactive and screen.is_file():
        # A stored PID is only used after verifying the exact executable, scene and workspace.
        import subprocess
        try:
            candidate=int(screen.read_text())
            if candidate<2:raise ValueError('invalid pid')
            process_info=subprocess.run(['/bin/ps','-p',str(candidate),'-o','command='],capture_output=True,text=True).stdout
            if GODOT in process_info and 'res://nerva/world.tscn' in process_info and str(ipc.resolve())+' living-open-visible ' in process_info:
                prior_pid=candidate
        except (ValueError,OSError):pass
    g=(EmbodiedGhost if embodied else GoalGhost)(folder/'ghost.sqlite3')
    db=g.memory.db
    practice=practice_class(db,practice_mode,version=6 if practice_torso_counter else (5 if practice_open_stride else (4 if practice_jointed_arms else None)))
    cart_practice=CartPractice(db,practice_mode if practice_mixed else "off")
    db.execute('CREATE TABLE IF NOT EXISTS live_trace(id INTEGER PRIMARY KEY,run TEXT,step INTEGER,data TEXT)')
    db.commit()
    brain=BrainPort(g,authoritative_peer='local_brain_boundary')
    server=await brain.start()
    port=server.sockets[0].getsockname()[1]
    pub=folder/'local-brain.json'
    dump(pub,{'url':f'ws://127.0.0.1:{port}','token':brain.token,'mode':'only-local','runtime':run})
    pub.chmod(0o600)
    args=[GODOT,'--path',str(BASE),*(['--headless'] if not visible else []),'res://ghost_goal_probe.tscn','--',
          str(ipc),'living-review' if capture else ('living-visible' if visible else 'living'),str(cycles)]
    if continuous:
        world_file=open_world((world_base or folder.parent/'local-world').resolve())
        args=[GODOT,'--path',str(BASE),*(['--headless'] if not visible else []),
              'res://nerva/world.tscn','--',str(ipc.resolve()),
              'living-open-review' if capture else ('living-open-visible' if visible else 'living-open'),str(cycles),str(world_file),*(['embodied'] if embodied else [])]
    transport=CharacterPort(ipc)
    await transport.__aenter__()
    if interactive:
        if prior_pid is None:
            with (folder/'character.log').open('a') as error_log:
                child=await asyncio.create_subprocess_exec(*args,stdout=error_log,stderr=error_log,start_new_session=True)
            prior_pid=child.pid
            screen.write_text(str(prior_pid))
        class DetachedBody:
            @property
            def returncode(self):
                try:os.kill(prior_pid,0);return None
                except ProcessLookupError:return 1
        app=DetachedBody()
    else:
        if practice_replan:
            with (folder/'godot-errors.log').open('ab') as logs:
                app=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.DEVNULL,stderr=logs)
        else:
            app=await asyncio.create_subprocess_exec(*args,stdout=asyncio.subprocess.DEVNULL,stderr=asyncio.subprocess.PIPE)
    step=0; recent={}; wait_task=None; visitors_present=set()
    rehearsal=RehearsalInput(rehearsal_inputs) if rehearsal_inputs is not None else None
    if rehearsal and (not embodied or brain_thought is None): raise ValueError('The rehearsal needs both Brain and embodied Ghost')
    heart_seq=0
    async def show_heart(kind, extra=None):
        nonlocal heart_seq
        if not rehearsal:return
        from rehearsal_conditions import snapshot
        heart_seq+=1
        await transport.send('heart_hud',{'step':step,'seq':heart_seq,'kind':kind,
            'levels':snapshot(g),'extra':extra or {}})
    walking=0
    skill_totals={k:0 for k in ("approach","cart_watch","cart_avoid")}
    next_seen_deadline=600. if practice_demo else 120.
    dump(folder/'status.json',{'state':'running','step':step,'run':run,'brain':'disconnected'})
    try:
        if control:
            wait_task=asyncio.create_task(control(pub,folder,run))
        while not (folder/STOP).exists() and (not cycles or step<cycles):
            seen=await transport.incoming(app,'seen',lambda x:x['step']==step,deadline=next_seen_deadline)
            stamp=max(wall(),g._event_wall)
            uid=run+'-'+str(step)
            initial_brain=None
            if rehearsal:
                seen=rehearsal.begin(g,seen,stamp,uid)
                context=seen["rehearsal_input"]
                await show_heart('conditions', {"scene":seen['place'],
                    "condition":context['body_condition'] or context['preceding'].get('condition') or "",
                    "senses":[k for k,v in context['senses'].items() if v["status"]=="observed"]})
                if heart_gate and step==0:
                    print("Godot表示確認待ち｜この間は稽古を始めない",flush=True)
                    while not (ipc/'heart-viewed').exists():
                        if app.returncode is not None or (folder/STOP).exists():return {"run":run,"steps":0}
                        await asyncio.sleep(.10)
                    print("Godot表示を確認｜条件を変える連続稽古を開始",flush=True)
                # Brain and Ghost receive the same observed scene and Heart snapshot.
                # Brain returns an assessment, never an action or a Heart write.
                initial_brain=await asyncio.to_thread(brain_thought.review,seen,{'kind':'scene_entry'}, {})
                seen['brain_context']=rehearsal.advisory(initial_brain)
                stamp=max(wall(),g._event_wall)
                print(rehearsal.status(seen)+f" ｜ Brain確認：{initial_brain['priority']}",flush=True)
            reply=g.dispatch(seen,stamp,uid)
            if rehearsal:
                from rehearsal_conditions import snapshot
                reply['heart_after_senses']=snapshot(g)
                await show_heart('choice',{'action':reply['intent']})
            scorer=cart_practice if practice_mixed and reply["intent"] in ("cart_watch","cart_avoid") else practice
            plan=scorer.propose(seen,reply)
            if plan:
                plan.setdefault('skill',reply['intent'])
                reply['motor_practice']=plan
            protected=reply['intent']=='protective_hold'
            requested=None if protected else ask_when_needed(g,brain,seen,stamp)
            if requested is not None:recent[requested]=step
            answers=[] if protected else [x for rid in recent if (x:=brain.result(rid)) is not None]
            for x in answers:recent.pop(x['request_id'],None)
            reply['stage_status']='Brain: '+('ローカル推論と接続' if brain_thought and brain_thought.online else ('接続中' if brain.connected else '切断・Ghostは続行'))+'\n'+reply['reason']
            if continuous:
                reply['stage_status']+=f"\n稽古場 {seen['place']} ／ 環境進行 {seen.get('world_beat',0)}"
            if rehearsal:
                reply['stage_status']+='\n'+rehearsal.status(seen)
                reply['stage_status']+='\nGhostの選択：'+reply['intent']
            affect=reply['ghost_affect']
            reply['stage_status']+=f"\n気分 {affect['mood']:.2f} ／ 普段 {affect['usual_mood']:.2f}"
            reply['stage_status']+=f"\n安心 {affect['comfort']:.2f} ／ 交流欲求 {affect['social']:.2f} ／ 愛着 {affect['affection']:.2f}"
            reply['speech']=[{'id':x['request_id'],'canonical_facts':canonical(x['brain_facts']),
                              'tone':x['expression']['tone'],'gesture':x['expression']['gesture']} for x in answers]
            if continuous and answers:
                reply['speech_media']=await asyncio.to_thread(prepare_speech,ipc,reply['speech'])
            await transport.send('intent',reply)
            cut_task=None
            if speech_cut_after is not None and reply.get('speech_media',{}).get('state')=='ready':
                async def stop_voice():
                    await asyncio.sleep(speech_cut_after)
                    await transport.send('speech_stop',{'step':step,'id':uid})
                cut_task=asyncio.create_task(stop_voice())
            interrupt=None
            exchanges=[]
            settled_brain=None
            scene_finished=False
            async def drain_body_feedback(fallback=()):
                if not rehearsal or assessment:return
                packets={seq:data for (take,seq),data in transport.body_feedback.items() if take==uid}
                for data in fallback:
                    if isinstance(data,dict) and data.get("id")==uid:
                        packets.setdefault(data.get("feedback_seq"),data)
                for seq,data in sorted(packets.items()):
                    if data.get("step")!=step:continue
                    result=rehearsal.body_feedback(g,data)
                    if not result:continue
                    prev=result["heart_before"]; actual=result["heart_after"]
                    print(f"身体→Ghost｜{data['kind']} t={data['world_s']:.2f}s ｜ 注意 {prev['attention']:.2f}→{actual['attention']:.2f} / 安心 {prev['comfort']:.2f}→{actual['comfort']:.2f}",flush=True)
                    await show_heart('body_return',{'body':data['kind'],'senses':['vision','touch'] if data['kind']=='interrupted_stop' else ['touch']})
            async def watch_body():
                while not scene_finished:
                    await drain_body_feedback()
                    await asyncio.sleep(.022)
            async def revise_in_scene():
                nonlocal interrupt
                last=0
                while not scene_finished:
                    event=transport.received.get('stage_event') or {}
                    if (event.get('step')!=step or event.get('id')!=uid or not
                            (last==0 and 'seq' not in event or event.get('seq')==last+1)):
                        await asyncio.sleep(.022)
                        continue
                    multi=coupled and 'seq' in event
                    if multi:last=event['seq']
                    if rehearsal:
                        await drain_body_feedback()
                        event=rehearsal.during(g,seen,event,wall())
                        await show_heart('observed',{'senses':[k for k,v in event['rehearsal_input']['senses'].items()
                                                               if v['status']=="observed"]})
                    assessment_record=None
                    if brain_thought:
                        try:
                            assessment_record=await asyncio.to_thread(brain_thought.review,seen,event,reply)
                            print(f"Brain {step+1:02d}｜判断 {assessment_record['model_priority']} → 境界適用 {assessment_record['priority']}｜{assessment_record['summary']}",flush=True)
                        except Exception as failure:
                            assessment_record={"engine":"local","priority":"clarify","summary":"No validated Brain answer. No instruction released.","error":type(failure).__name__}
                            print(f"Brain {step+1:02d}｜判断を取得できず：{type(failure).__name__}",flush=True)
                    choice_event=dict(event,brain_assessment=assessment_record) if assessment_record else event
                    decision=g.revise_in_scene(seen,choice_event,reply,stamp)
                    await show_heart('choice',{'action':decision['action']})
                    interrupt={'observation':event,'decision':decision,'brain_assessment':assessment_record}
                    payload={**decision,"brain_label":assessment_record.get("priority","") if assessment_record else ""}
                    if multi:
                        payload["seq"]=event["seq"]
                        exchanges.append(interrupt)
                        old_body=event.get("body") or {}
                        print(f"往復 {event['seq']}｜{event['path']}／身体 {old_body.get('stance','?')} z={old_body.get('z_m','?')} → Ghost {decision['action']}",flush=True)
                    await transport.send('stage_revision',payload)
                    if not multi:return
            replan_task=asyncio.create_task(revise_in_scene()) if practice_replan else None
            feedback_task=asyncio.create_task(watch_body()) if rehearsal else None
            try:
                if coupled and world_base and json.loads((world_base/'world-clock.json').read_text()).get('coached_course'):
                    deadline=time.monotonic()+48.
                    while True:
                        body=transport.received.get('finish') or {}
                        if body.get('step')==step and body.get('id')==uid:break
                        receipt=ipc/f'body-finish-{step}.json'
                        if receipt.is_file():
                            candidate=json.loads(receipt.read_text())
                            if candidate.get('step')==step and candidate.get('id')==uid:
                                body=candidate
                                print(f'第{step+1}景：身体結果をMac内の控えから受領。',flush=True)
                                break
                        if time.monotonic()>deadline or app.returncode is not None:
                            raise TimeoutError(f'身体結果が未着：第{step+1}景')
                        await asyncio.sleep(.04)
                else:
                    body=await transport.incoming(app,'finish',lambda x:x['step']==step and x['id']==uid)
            finally:
                scene_finished=True
                if replan_task:
                    if not replan_task.done():replan_task.cancel()
                    res=await asyncio.gather(replan_task,return_exceptions=True)
                    if isinstance(res[0],Exception):raise res[0]
                if feedback_task:
                    if not feedback_task.done():feedback_task.cancel()
                    feedback_result=await asyncio.gather(feedback_task,return_exceptions=True)
                    if isinstance(feedback_result[0],Exception):raise feedback_result[0]
                if cut_task:
                    cut_task.cancel()
                    await asyncio.gather(cut_task,return_exceptions=True)
            if rehearsal:
                await drain_body_feedback(body.get('body_feedback') or [])
                if rehearsal.motion_events:
                    pending=max(e["event"]["world_s"] for e in rehearsal.motion_events)
                    included=[e["world_s"] for exchange in exchanges
                        for e in ((exchange.get("brain_assessment") or {}).get("observed") or {}).get("rehearsal_input",{}).get("body_feedback",[])]
                    if not included or max(included)<pending:
                        # If the final contact/step came after the last normal review, close the
                        # reasoning loop with actual measurements, not the planned action.
                        from rehearsal_conditions import snapshot
                        last=rehearsal.motion_events[-1]["event"]
                        context=seen["rehearsal_input"]
                        current={k:context[k] for k in ("place","body_condition","relationship","relevant_experience")}
                        current["heart"]=snapshot(g)
                        facts={k:last[k] for k in ("kind","world_s","path_now","speed_m_s","grounded") if k in last}
                        obs={"kind":"body_return","path":last.get("path_now"),"returned_body":facts,"rehearsal_input":current}
                        settled_brain=await asyncio.to_thread(brain_thought.review,seen,obs,reply)
                        print(f"Ghost→Brain｜身体の結果を再読：{settled_brain['priority']}｜{settled_brain['summary']}",flush=True)
            media=reply.pop('speech_media',None)
            if media:
                reply['speech_media']={k:v for k,v in media.items() if k!='weights'}
                if not capture and media.get('file'):(ipc/media['file']).unlink(missing_ok=True)
            facts_received={f['request_id']:f for f in body.get('fact_receipts',[])}
            if any((x['request_id'] not in facts_received or facts_received[x['request_id']]['observed_sha256']!=x['facts_sha256']
                    or facts_received[x['request_id']]['tone']!=x['expression']['tone']
                    or facts_received[x['request_id']].get('gesture')!=x['expression']['gesture']
                    or not .015<facts_received[x['request_id']].get('gesture_peak_rad',0)<.35) for x in answers):
                raise RuntimeError('Character did not acknowledge the exact Brain facts')
            before={'mood':g.runtime.mood,'comfort':g.runtime.comfort,'usual_mood':g.runtime.recovery_mood}
            if assessment:
                if (body.get("id")!=reply["id"] or body.get("object")!=reply["object"] or
                        not body.get("constraints_ok")):raise RuntimeError("Assessment body reply failed integrity")
                # No outcome learning, relationship recording or checkpoint writes in a frozen take.
                g.pending=None
            elif not g.receive(body):raise RuntimeError('Body reply was invalid; not written as a memory')
            practice_result=scorer.accept(plan,body,uid)
            if plan and not accelerated:
                print(f"稽古学習 {plan['scene']} 設定{plan['recipe']} → {practice_result['state']} ／ 採用 {practice_result.get('selected_after','–')}",flush=True)
            after={'mood':g.runtime.mood,'comfort':g.runtime.comfort,'usual_mood':g.runtime.recovery_mood}
            # The known person can be noticed without watching an object; store only sensed presence.
            visitor=next((v for v in seen['visible'] if v.get('kind')=='person' and v.get('identity')),None)
            present={visitor['identity']} if visitor else set()
            if not assessment and visitor and visitor['identity'] not in visitors_present:
                from ghost_core import SemanticEvent
                # A virtual observation is not a claim about the person's intentions.
                v=SemanticEvent(uid+'-visible','social_approach',stamp,visitor['identity'])
                g.record(v,g.heart.snapshot(),situation=seen['place'],
                         outcome='positive' if reply['intent']=='acknowledge' and body['world_status']=='acknowledged' else 'unknown')
            visitors_present=present
            if exchanges and not assessment:
                # Store only decisions whose subsequent physical result was witnessed.
                marks=body.get("revision_readback",{}).get("same_scene",[])
                by_seq={z["observed"]["seq"]:z for z in marks}
                from ghost_core import SemanticEvent
                applied=[]
                for e in exchanges:
                    e["experience_saved"]=False
                    obs=e["observation"]; decision=e["decision"]
                    mark=by_seq.get(obs["seq"],{}).get("received",{})
                    if (body.get("constraints_ok") and mark.get("action")==decision["action"]
                            and (e.get("brain_assessment") or {}).get("model_priority")):
                        applied.append((e,mark))
                for k,(e,mark) in enumerate(applied):
                    obs=e["observation"]; decision=e["decision"]; action=decision["action"]
                    if k and applied[k-1][0]["decision"]["action"]==action:
                        continue  # Re-observations within the same gesture/step are not fresh choices.
                    later=next(((v,m) for v,m in applied[k+1:] if v["decision"]["action"]!=action),None)
                    if not later:continue
                    new_event,_=later
                    # Intermediate observations keep timing honest; only consider those after the applied command.
                    later_poses=[z["observed"] for z in marks if mark["t_s"]<=z["observed"]["observed_s"]<=new_event["observation"]["observed_s"]]
                    if not later_poses:continue
                    final=later_poses[-1]["body"]
                    advance=final["z_m"]-mark["z_m"]
                    ok=(action=="yield" and obs["path"]=="occupied" and any(z["body"]["stance"]=="settled" for z in later_poses)
                        or action=="keep_goal" and obs["path"]=="clear" and advance>.035)
                    if not ok:continue
                    g.record(SemanticEvent(uid+"-closed-"+str(obs["seq"]),"closed_route:"+action,stamp),
                        g.heart.snapshot(),situation=decision["observation_key"],outcome="positive",
                        facts=f"measured body advance {advance:.3f}m; next observed stance {final['stance']}")
                    e["experience_saved"]=True
            elif interrupt:
                interrupt['experience_saved']=False if assessment else g.record_revision(seen,interrupt,body,stamp)
            sensory_result=rehearsal.finish(body) if rehearsal else None
            if rehearsal:
                rehearsal.return_tactile(g, sensory_result, body)
                await show_heart('result',{'body':body['world_status']})
            if not assessment:g.checkpoint(at_ms=stamp)
            data={'body_return':list(rehearsal.motion_events) if rehearsal else [],'body_return_brain':settled_brain,'rehearsal_result':sensory_result,'initial_brain':initial_brain if rehearsal else None,'run':run,'step':step,'seen':seen,'intent':reply,'body':body,
                  'character_reconnects':transport.resume_count,'brain_connected':brain.connected,'brain_query':requested,'brain_answers':answers,'movement_practice':practice_result,
                  'elapsed_ms':g.runtime.elapsed_ms,'ghost_before_body':before,'ghost_after_body':after,'replan':interrupt,'exchanges':exchanges}
            trace_app(db,run,step,data,[x['request_id'] for x in answers])
            dump(folder/'status.json',{'state':'running','step':step+1,'run':run,'brain_connected':brain.connected,
                                      'reconnects':transport.resume_count,'last_intent':reply['intent'],'last_result':body['world_status'],'heartbeat_ms':wall(),
                                      'thought_engine_connected':bool(brain_thought and brain_thought.online)})
            if not accelerated:print(f"{step:03d} {reply['intent']} / {body['world_status']} Brain:{'ON' if brain.connected else 'OFF'}",flush=True)
            feedback=practice_progress(data) if practice_progress else None
            ack={'step':step}
            if practice_live and isinstance(feedback,dict):ack['coaching']=feedback
            if rehearsal and cycles and step+1>=cycles:
                await show_heart('finished',{'body':body['world_status']})
            if practice_scenes:
                done=practice_result.get('state')=='recorded' and practice_result.get('safe')
                walking+=int(bool(done))
                if done:skill_totals[reply["intent"]]+=1
                rest_ms=0
                if reply['intent']=='sleep':
                    started=g.runtime.sleep_started_ms
                    rest_ms=max(1000,180000-g.runtime.elapsed_ms+started) if started is not None else 180000
                elif reply['intent']=='drowsy':
                    rest_ms=15000
                next_seen_deadline=max(120.,rest_ms/1000+25.)
                ack['practice']={'round':step+1,'walking':walking,'state':practice_result['state'],
                        'recipe':practice_result.get('recipe',-1),'selected':practice_result.get('selected_after',0),
                        'safe':bool(done),'rest_ms':rest_ms,'count':len(practice.history()),'skills':skill_totals.copy()}
                ack['exercise_finished']=bool(practice_target and (min(skill_totals.values())>=practice_target if practice_mixed else walking>=practice_target))
            await transport.send('ack',ack)
            step+=1
            if ack.get('exercise_finished'):break
            if wait_task and wait_task.done():wait_task.result()
        if wait_task:await asyncio.wait_for(wait_task,8)
        if practice_scenes and visible and not interactive:
            if review_hold_s:
                dump(folder/'status.json',{'state':'review','step':step,'run':run,'heartbeat_ms':wall(),
                                           'thought_engine_connected':bool(brain_thought and brain_thought.online)})
            try:await asyncio.wait_for(app.wait(),max(4.2,review_hold_s))
            except TimeoutError:pass
        return {'process':os.getpid(),'run':run,'steps':step,'brain':brain.stats,'restore_ms':g.resume_gap,
                'trace':[json.loads(x['data']) for x in db.execute('SELECT data FROM live_trace WHERE run=? ORDER BY step',(run,))]}
    finally:
        if wait_task and not wait_task.done():wait_task.cancel()
        if not interactive:
            if app.returncode is None:
                try:app.terminate()
                except ProcessLookupError:pass
            _,stderr=await app.communicate()
            if stderr and b'SCRIPT ERROR' in stderr:print(stderr.decode(errors='replace'),flush=True)
        elif (folder/STOP).exists() or practice_demo:
            # The explicit STOP ends the entire rehearsal; a Ghost process crash alone does not.
            if app.returncode is None:
                try:os.kill(prior_pid,signal.SIGTERM)
                except ProcessLookupError:pass
            screen.unlink(missing_ok=True)
        if not capture:
            for wav in ipc.glob("speech-*.wav"):wav.unlink(missing_ok=True)
        await transport.__aexit__(None,None,None)
        server.close();await server.wait_closed()
        pub.unlink(missing_ok=True)
        dump(folder/'status.json',{'state':'stopped','step':step,'run':run,'heartbeat_ms':wall()})
        db.close()
        mutex.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--folder',type=Path,default=HERE/'living-data')
    p.add_argument('--cycles',type=int,default=0)
    p.add_argument('--visible',action='store_true')
    p.add_argument('--continuous',action='store_true')
    p.add_argument('--practice',choices=['off','train','frozen'],default='off')
    p.add_argument('--internal-review',action='store_true')
    p.add_argument('--embodied',action='store_true')
    a=p.parse_args()
    if a.cycles<0: p.error('nonnegative number of cycles')
    try:asyncio.run(living(a.folder.resolve(),cycles=a.cycles,visible=a.visible or a.internal_review,capture=a.internal_review,continuous=True,embodied=a.embodied,practice_mode=a.practice))
    except KeyboardInterrupt:pass
if __name__=='__main__':main()
