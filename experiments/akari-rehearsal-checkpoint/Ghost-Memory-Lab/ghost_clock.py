"""Elapsed-time persistence for the existing Ghost runtime (Mac lab only)."""
import json, time
from dataclasses import asdict
from pathlib import Path
from ghost_auto import GhostAutonomy
from ghost_core import HeartSnapshot
from learning import PersistentGhost
from ghost_growth import Growth

def wall_ms():
    return time.time_ns()//1_000_000

class RestartableGhost(PersistentGhost):
    def __init__(self, path:Path, *, at_ms:int|None=None, resume_elapsed:bool=True):
        super().__init__(path)
        now=wall_ms() if at_ms is None else at_ms
        self.growth=Growth(self.memory)
        self.memory.db.execute("""CREATE TABLE IF NOT EXISTS clock_checkpoint(
                          slot INTEGER PRIMARY KEY CHECK(slot=1), version INTEGER NOT NULL,
                          wall_ms INTEGER NOT NULL, payload TEXT NOT NULL)""")
        got=self.memory.db.execute('SELECT * FROM clock_checkpoint WHERE slot=1').fetchone()
        self._wall=now
        self._event_wall=now
        self.resume_gap=None
        self.clock_warning=None
        self.restored_extra={}
        if got:
            if got['version']!=1: raise ValueError('unsupported Ghost clock checkpoint')
            data=json.loads(got['payload'])
            self.restored_extra=data.get('extra',{})
            self.runtime=GhostAutonomy(**data['runtime'])
            self.heart.observe(HeartSnapshot(**data['heart']))
            if 'comfort' not in data['runtime']:
                self.runtime.comfort=self.heart.snapshot().comfort
            if now < got['wall_ms']:
                # Do not invent elapsed time or rewind the body's clock.
                self.clock_warning='wall_clock_moved_backward'
            else:
                self.runtime.recovery_mood=self.growth.baseline(now)
                self.resume_gap=now-got['wall_ms']
                if resume_elapsed:
                    self.advance(self.resume_gap)
        else:
            self.runtime.recovery_mood=self.growth.baseline(now)
    def advance(self,dt_ms:int):
        if dt_ms<0:raise ValueError('Ghost elapsed time cannot go backward')
        self.runtime.tick(self.runtime.elapsed_ms+dt_ms)
        self.heart.observe(HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms))
        return self.runtime.action
    def choose(self,event,situation,*,override=False):
        # One elapsed-time source for both cue-free clock and event decisions.
        # Older/unknown time may not silently turn into a normal experience.
        timestamp=max(self._event_wall,self._wall)
        if event.occurred_ms<timestamp:
            raise ValueError('out-of-order world event')
        if event.occurred_ms>self._event_wall:
            self.runtime.recovery_mood=self.growth.baseline(event.occurred_ms)
            self.advance(event.occurred_ms-self._event_wall)
            self._event_wall=event.occurred_ms
        self._epoch_ms=event.occurred_ms-self.runtime.elapsed_ms
        return super().choose(event,situation,override=override)
    def checkpoint(self,*,at_ms:int|None=None,extra=None):
        now=wall_ms() if at_ms is None else at_ms
        if now<self._wall:raise ValueError('clock change; refusing to record elapsed time')
        payload=json.dumps({'runtime':asdict(self.runtime),'heart':asdict(self.heart.snapshot()),'extra':extra or {}})
        with self.memory.db:
            self.memory.db.execute('INSERT OR REPLACE INTO clock_checkpoint VALUES (1,1,?,?)',(now,payload))
