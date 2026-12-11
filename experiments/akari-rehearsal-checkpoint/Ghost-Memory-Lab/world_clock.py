"""Local rehearsal environment clock. No Ghost, Brain, intent or training data dependency."""
import json,os,secrets,time
from pathlib import Path

def open_world(folder:Path,*,now_ms=None):
    folder.mkdir(parents=True,exist_ok=True,mode=0o700)
    p=folder/'world-clock.json'
    if not p.exists():
        now=time.time_ns()//1_000_000 if now_ms is None else now_ms
        try:
            fd=os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd,'w') as f:
                json.dump({'version':1,'epoch_ms':now,'seed':secrets.randbelow(2**25),'beat_ms':4800},f)
                f.flush();os.fsync(f.fileno())
    state=json.loads(p.read_text())
    if (state.get('version')!=1 or type(state.get('epoch_ms')) is not int or type(state.get('seed')) is not int
            or type(state.get('beat_ms')) is not int or not 1000<=state['beat_ms']<=60000):
        raise ValueError('Invalid independent world clock')
    return p
