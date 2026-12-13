"""Run AKARI on one computer: Brain, Ghost, passive Character, and local memory."""
import argparse
import asyncio
import fcntl
import json
import os
from pathlib import Path
import secrets
import shutil
import signal
import sys

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'nerva'), str(ROOT / 'Ghost-Memory-Lab')]

from brain_thought_local import BrainEngine
from character_port import CharacterPort
from embodied_ghost import EmbodiedGhost
from ghost_clock import wall_ms
from world_verify import dump
from world_clock import open_world

# These are observable facts, not scenario labels, goal suggestions or instructions.
PERCEPT_FIELDS = frozenset(('id', 'visibility', 'kind', 'distance', 'brightness',
    'relative_m', 'bearing_rad', 'visible_form', 'observed_approach_m_s', 'identity',
    'meaning_unknown', 'route_observed', 'detail', 'foot_in_path', 'heading_toward_feet',
    'observed_lateral_speed_m_s'))
RESULT_FIELDS = frozenset(('world_status', 'constraints_ok', 'object'))

def observation(raw, step):
    return {'step': step, 'place': 'akari-room', 'cue': None,
            'visible': [{k: v for k, v in o.items() if k in PERCEPT_FIELDS}
                        for o in raw['visible'] if o.get('visibility') == 'visible']}

def observed_route(seen):
    return next((x['route_observed'] for x in seen['visible'] if
                 x.get('route_observed') in ('clear', 'blocked', 'unverified')), 'unknown')

class IndependentGhost(EmbodiedGhost):
    def pick(self, seen, at):
        d = super().pick(seen, at)
        # Brain cannot move the body or select Ghost's goal. At a reported
        # impasse it can add caution, but cannot turn an unknown route into a clear one.
        if d['intent'] == 'approach' and (not any(o['id'] == d['object'] and o.get('route_observed') == 'clear' for o in seen['visible'])
                                       or seen['brain_context']['priority'] == 'human_safety'):
            if self.focus:
                self.focus.purpose = 'inspect'
            return {**d, 'intent':'inspect', 'reason':'inspection_without_approach_until_clear'}
        return d

async def decide(ghost, brain, seen, previous, uid):
    route = observed_route(seen)
    context = {'kind': 'autonomous_observation', 'path': route,
               'autonomous_observation': {
                   'visible': [{k:o[k] for k in ('id','kind','distance','visible_form','meaning_unknown','route_observed') if k in o}
                               for o in seen['visible']][:12],
                   'heart': {k:round(getattr(ghost.runtime,k), 3)
                             for k in ('mood','curiosity','attention','sleepiness','comfort')},
                   'previous_body': previous}}
    memo = await asyncio.to_thread(brain.review, seen, context, {})
    seen['brain_context'] = {'priority': memo['priority'], 'summary': memo['summary']}
    return ghost.dispatch(seen, max(wall_ms(), ghost._event_wall), uid)

def accept(ghost, body, command):
    if (body.get('id') != command['id'] or body.get('step') != command['step'] or
        body.get('constraints_ok') is not True or not ghost.receive(body)):
        raise RuntimeError('Did not receive a verified result for the active intent')
    ghost.checkpoint(at_ms=max(wall_ms(), ghost._event_wall))
    return {k:v for k,v in body.items() if k in RESULT_FIELDS}

async def run(folder, godot, headless, cycles, brain_factory=BrainEngine):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    with (folder/'session.lock').open('a') as mutex:
        try:
            fcntl.flock(mutex, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as exc:
            raise RuntimeError('この保存先のAKARIは起動中') from exc
        if (folder/'STOP').exists():
            raise RuntimeError('STOPが有効なので起動しません')
        token = secrets.token_hex(8)
        ghost = IndependentGhost(folder/'ghost.sqlite3')
        step = 0
        status = 'failed'
        try:
            previous = None  # Motion from a prior process is never replayed.
            ipc = folder/('character-' + token)
            ipc.mkdir(mode=0o700)
            world = open_world(folder/'environment')
            with brain_factory(folder/'local-brain.log') as brain:
                async with CharacterPort(ipc) as port, _Body(godot, headless, ipc, world) as app:
                    while not stop.is_set() and not (folder/'STOP').exists() and (not cycles or step < cycles):
                        raw = await port.incoming(app, 'seen', lambda d:d.get('step')==step, deadline=10)
                        if raw.get('cue') is not None:
                            raise RuntimeError('Independent runtime rejects directed action cues')
                        seen = observation(raw, step)
                        command = await decide(ghost, brain, seen, previous, f'{token}-{step}')
                        if stop.is_set() or (folder/'STOP').exists():
                            break
                        await port.send('intent', command)
                        result = await port.incoming(app, 'finish', lambda r:r.get('id')==command['id'], deadline=18)
                        previous = accept(ghost, result, command)
                        await port.send('ack', {'step':step})
                        step += 1
                        dump(folder/'status.json', {'state':'running','run':token,'verified_results':step,
                             'last_intent':command['intent'],'last_result':previous['world_status']})
                        print(f'{step} | Ghost: {command["intent"]} | NERVA: {previous["world_status"]}', flush=True)
            status = 'stopped'
        finally:
            dump(folder/'status.json', {'state':status,'run':token,'verified_results':step})
            ghost.memory.close()
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
    return step

class _Body:
    def __init__(self, godot, headless, ipc, world):
        self.args = [godot, '--path', str(ROOT), *(['--headless'] if headless else []),
                     'res://nerva/world.tscn', '--', str(ipc),
                     'living-open-autonomous' if headless else 'living-open-autonomous-visible',
                     '0', str(world), 'embodied']
    async def __aenter__(self):
        self.app = await asyncio.create_subprocess_exec(*self.args)
        return self.app
    async def __aexit__(self, *exc):
        if self.app.returncode is None:
            try:
                self.app.terminate()
            except ProcessLookupError:
                pass
            try:
                await asyncio.wait_for(self.app.wait(), 3)
            except TimeoutError:
                self.app.kill()
                await self.app.wait()

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--data-dir', type=Path, default=Path.home()/'.local/share/akari-independent')
    p.add_argument('--godot', default=os.environ.get('AKARI_GODOT', shutil.which('godot') or
                                                     '/Applications/Godot.app/Contents/MacOS/Godot'))
    p.add_argument('--headless', action='store_true')
    p.add_argument('--cycles', type=int, default=0, help='limit for verification only; normally runs until stopped')
    a = p.parse_args()
    if a.cycles < 0: p.error('cycles must be nonnegative')
    asyncio.run(run(a.data_dir.expanduser().resolve(), a.godot, a.headless, a.cycles))

if __name__ == '__main__':
    main()
