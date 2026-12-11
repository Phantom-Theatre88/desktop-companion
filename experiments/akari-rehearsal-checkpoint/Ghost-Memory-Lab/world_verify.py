"""Real Godot VRM run in a test WORLD (no LLM, no recorded clip, no live user data)."""
import json, os, shutil, subprocess, sys, tempfile, time, uuid
from contextlib import closing
from pathlib import Path
from ghost_core import SemanticEvent, HeartSnapshot
from learning import PersistentGhost
from ghost_clock import RestartableGhost
BASE=Path(__file__).resolve().parent.parent
GODOT='/Applications/Godot.app/Contents/MacOS/Godot'
EPOCH=1766000000000
def dump(path,obj):
    t=path.with_suffix('.tmp');t.write_text(json.dumps(obj,ensure_ascii=False));t.replace(path)
def wait_for(app,path,verify):
    end=time.monotonic()+14
    while time.monotonic()<end:
        if path.exists():
            v=json.loads(path.read_text())
            if verify(v):return v
        if app.poll() is not None:break
        time.sleep(.025)
    raise RuntimeError(f'No verified stage result for {path.name}: exit={app.poll()}')
def run(db,n,phase,*,integrated_clock=False):
    with tempfile.TemporaryDirectory(prefix='akari-ghost-world-') as tmp:
        ipc=Path(tmp)
        seed=uuid.uuid4().hex[:10]
        app=subprocess.Popen([GODOT,'--headless','--path',str(BASE),'res://ghost_world_probe.tscn','--',
                              tmp,seed,str(n),phase],stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        start_stamp=EPOCH+(0 if phase=='learn' else (17000 if phase=='learn_retreat' else 25000))
        g=(RestartableGhost(db,at_ms=start_stamp) if integrated_clock else PersistentGhost(db,HeartSnapshot(.60,.50,0)))
        trace=[]
        try:
            with closing(g.memory):
                for i in range(n):
                    eid=f'{seed}-{i}'
                    seen=wait_for(app,ipc/'seen.json',lambda v:v['id']==eid)
                    # Pose is never incoming evidence. The stage reports a sensed visit only.
                    stamp=EPOCH+(i*3000 if phase=='learn' else (17000 if phase=='learn_retreat' else 25000))
                    event=SemanticEvent(eid,seen['kind'],stamp,seen['actor'])
                    situation=seen['place']
                    decision=g.choose(event,situation)
                    dump(ipc/'command.json',{'id':eid,'intent':decision['intent']})
                    result=wait_for(app,ipc/'result.json',lambda v:v['id']==eid)
                    if result['intent_received']!=decision['intent'] or not result['rig_bound'] or not result['constraints_ok']:
                        raise RuntimeError('Rig did not execute the corresponding trial')
                    # Objective stay/leave: no inferred intentions, and no invented emotion.
                    episode_outcome='positive' if result['visitor_remained_visible'] and result['visitor_nearest_m']<1.6 else 'unknown'
                    if phase=='learn':
                        g.record(event,g.heart.snapshot(),situation=situation,outcome=episode_outcome)
                    saved_own_attempt=(phase=='learn_retreat' and g.record_outcome(eid,stamp,situation,decision['intent'],result))
                    print(f"[{phase} {i+1}/{n}] 観測→{decision['intent']}→骨格実測 {result['head_peak_rad']:.3f} rad／相手が残った={result['visitor_remained_visible']}",file=sys.stderr,flush=True)
                    trace.append({'seen':seen,'decision':decision,'body':result,'recorded':phase=='learn','own_attempt_saved':saved_own_attempt})
                    dump(ipc/'acked.json',{'id':eid})
                counts=g.memory.counts()
                if integrated_clock:
                    g.checkpoint(at_ms=stamp)
            out,_=app.communicate(timeout=6)
            if app.returncode or b'SCRIPT ERROR' in out:
                raise RuntimeError(out.decode(errors='replace'))
            return {'process':os.getpid(),'trace':trace,'counts':counts,
                    'resume_gap_ms':g.resume_gap if integrated_clock else None,
                    'clock_integrated':integrated_clock}
        except Exception:
            if app.poll() is None:app.terminate()
            out,_=app.communicate(timeout=6)
            print(out.decode(errors='replace'),file=sys.stderr)
            raise
def main():
    if len(sys.argv)>1:
        mode,path=sys.argv[1:3];print(json.dumps(run(Path(path),5 if mode=='learn' else 1,mode,integrated_clock='--integrated-clock' in sys.argv)))
        return
    d=Path('world-verification');d.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='akari-world-proof-') as tmp:
        p=Path(tmp)
        commands=[('learn',p/'trained.sqlite3'),('probe',p/'trained.sqlite3'),('probe',p/'control.sqlite3'),
                  ('other',p/'trained.sqlite3'),('unknown',p/'trained.sqlite3'),('retreat',p/'trained.sqlite3')]
        runs=[]
        for m,f in commands:
            print(f'▶ 実行中｜{m}（Godotの仮義体から結果を取得）',flush=True)
            runs.append(json.loads(subprocess.check_output([sys.executable,'-B',__file__,m,str(f)],text=True)))
        trained,known,blank,other,unknown,retreat=runs
        shutil.copy2(p/'trained.sqlite3',p/'exposed.sqlite3')
        def scenario(mode,db):
            print(f'▶ 実行中｜{mode}（身体の結果と人物記憶を分離）',flush=True)
            return json.loads(subprocess.check_output([sys.executable,'-B',__file__,mode,str(db)],text=True))
        learned_retreat=scenario('learn_retreat',p/'exposed.sqlite3')
        after_retreat=scenario('after_retreat',p/'exposed.sqlite3')
        clean_control=scenario('after_retreat',p/'trained.sqlite3')
        a,b=known['trace'][0],blank['trace'][0]
        assert trained['process']!=known['process'], 'must reopen in a distinct OS process'
        assert trained['counts']['trends']==1
        assert a['seen']['actor']==b['seen']['actor'] and a['seen']['place']==b['seen']['place']
        assert a['decision']['heart']==b['decision']['heart']
        assert a['decision']['intent']=='attend' and b['decision']['intent']=='idle'
        assert a['body']['head_peak_rad']>.08 and b['body']['head_peak_rad']<.001
        assert other['trace'][0]['decision']['intent']=='idle', 'memory must not leak to a different actor'
        assert unknown['trace'][0]['decision']['intent']=='idle', 'unknown actor must not inherit the relationship'
        assert retreat['trace'][0]['decision']['intent']=='attend'
        assert not retreat['trace'][0]['body']['visitor_remained_visible'], 'intention and outcome must differ'
        interrupted=learned_retreat['trace'][0]
        cautious,unexposed=after_retreat['trace'][0],clean_control['trace'][0]
        assert interrupted['own_attempt_saved'] and not interrupted['body']['visitor_remained_visible']
        assert learned_retreat['process']!=after_retreat['process']
        assert cautious['decision']['intent']=='observe_before_engaging'
        assert unexposed['decision']['intent']=='attend'
        assert cautious['decision']['reason']=='prior_own_action_did_not_complete'
        assert {k:v for k,v in cautious['decision']['evidence'].items()} == unexposed['decision']['evidence'], 'do not blame the visitor'
        assert cautious['decision']['heart']==unexposed['decision']['heart']
        assert cautious['seen']['actor']==unexposed['seen']['actor']
        assert .025<cautious['body']['head_peak_rad']<unexposed['body']['head_peak_rad']*.8
        dump(d/'result.json',{'trained':trained,'after_restart':known,'empty_memory_control':blank,
                             'other_actor':other,'unknown_actor':unknown,'visitor_retreat':retreat,
                             'learned_retreat':learned_retreat,'after_retreat':after_retreat,'clean_control':clean_control,
                             'scope':'controlled virtual visitors; test only, no naturalness or finished Ghost claim'})
        print('PASS: Godot observations → Ghost intent → NERVA / actual virtual skeleton → observation → Ghost memory → next choice after a new process')
        print('PASS: 相手が去った経験 → 自分の行動結果として保存 → 再起動後はまず様子を見る。相手の記憶は変更なし。')
    print(f"after restart with memory={a['decision']['intent']} head={a['body']['head_peak_rad']:.3f} rad; without memory={b['decision']['intent']} head={b['body']['head_peak_rad']:.3f} rad")
if __name__=='__main__':main()
