"""Run AKARI on one computer: Brain, Ghost, passive Character, and local memory."""
import argparse
import asyncio
import fcntl
import json
import math
import select
import os
from pathlib import Path
import secrets
import shutil
import signal
import sys

ROOT = Path(__file__).resolve().parent
sys.path[:0] = [str(ROOT / 'nerva'), str(ROOT / 'Ghost-Memory-Lab')]

from brain_thought_local import BrainEngine, InvalidBrainReview
from brain_boundary import expression_style
from nerva.conversation import Inbox
from akari_desk import Partner, handle_input, DESK_CONTEXT_TOKENS
from nerva.scene_awareness import snapshot as scene_snapshot, read_scene, SceneTracks
from nerva.outcome_evidence import hand_contact_readback, physical_hand_readback
from nerva.notion_memory import MemoryUnavailable
from nerva import talk as nerva_talk
from ghost_core import SemanticEvent, HeartSnapshot
from nerva.work_voice import prepare_next, clear_interrupted, finish, observed
from character_port import CharacterPort
from embodied_ghost import EmbodiedGhost
from ghost_clock import wall_ms
from ghost_goals import Focus
from self_direction import propose, validate, UNAVAILABLE
from nerva.open_intent import OwnIntent, bind as bind_own_intent, formulate as formulate_own_intent, formulate_body_request, blocked_evidence
from nerva.step_evidence import step_effect
from nerva.speaker_evidence import speaker_effect
from independent_experience import ExperienceIndex
from view_memory import ViewMemory
from body_learning import BodyLearning, numbers
from nerva.whole_body import WholeBody, AXES, stance_state
from object_words import ObjectWords, lesson_input
from outcome_evidence import evidence as outcome_evidence, for_ghost, gaze_readback, joint_sense_readback, inspection_effect, endpoint_effect
from object_attunement import ObjectAttunement, SurfaceAppraisal
from motor_practice import MotorPractice
from free_practice import FreePractice, FreeCadence
from cart_practice import CartPractice
from rehearsal_conditions import snapshot as heart_snapshot
from workdesk import WorkDesk
from world_verify import dump
from world_clock import open_world

# These are observable facts, not scenario labels, goal suggestions or instructions.
PERCEPT_FIELDS = frozenset(('id', 'visibility', 'kind', 'distance', 'brightness',
    'relative_m', 'bearing_rad', 'visible_form', 'observed_approach_m_s', 'identity',
    'meaning_unknown', 'route_observed', 'detail', 'foot_in_path', 'heading_toward_feet',
    'observed_lateral_speed_m_s', 'public_call', 'call_binding', 'optics'))
RESULT_FIELDS = frozenset(('world_status', 'constraints_ok', 'object'))

def surface_observation(raw):
    """Validate just what the camera counted, never infer contact or shape."""
    if not isinstance(raw,dict):
        return None
    current,recent=raw.get("current_face_count"),raw.get("recent_face_count")
    a,b=raw.get("opposed_current"),raw.get("opposed_recent")
    if (type(current) is not int or type(recent) is not int or not 0<=current<=recent<=6
            or type(a) is not bool or type(b) is not bool
            or (a and (current<2 or not b)) or (b and recent<2)):
        return None
    return {"current_face_count":current,"recent_face_count":recent,
            "opposed_current":a,"opposed_recent":b}


def observation(raw, step):
    place=raw.get('place')
    seen={'step': step, 'place': place[:100] if isinstance(place,str) and place else 'akari-room', 'cue': None,
            'visible': [{k: v for k, v in o.items() if k in PERCEPT_FIELDS}
                        for o in raw['visible'] if o.get('visibility') == 'visible']}
    for clean_view,original in zip(seen['visible'],(o for o in raw['visible'] if o.get('visibility')=='visible')):
        sight=surface_observation(original.get('surface_observation'))
        if sight is not None:clean_view['surface_observation']=sight
        offset=original.get('visual_offset_rad')
        if (clean_view.get('kind')=='surface' and type(offset) in (int,float)
                and math.isfinite(offset) and 0<=offset<=math.pi):
            clean_view['visual_offset_rad']=offset
    daily=raw.get('room_mobility')
    if isinstance(daily,dict) and type(daily.get('heading')) in (int,float) and math.isfinite(daily['heading']):
        seen['room_heading']=round(math.degrees(daily['heading']))
    measured=raw.get('own_body_sense')
    if 'room_heading' in seen and isinstance(measured,dict) and type(measured.get('motor_available')) is bool:
        sensed={key:[round(float(x),4) for x in measured[key]] for key,limit in (
            ('left_hand_relative_to_shoulder_m',2.),('left_forearm_relative_angles_rad',math.pi+.01),
            ('pelvis_local_m',3.)) if numbers(measured.get(key),3,limit)}
        if len(sensed)==3:
            seen['own_body_sense']={**sensed,'motor_available':measured['motor_available']}
    support=raw.get('whole_support')
    if ('room_heading' in seen and isinstance(support,dict) and support.get('available_axes')==AXES
            and isinstance(support.get('floor_proxy'),dict)):
        floor={}
        for side in ('left','right'):
            side_read=support['floor_proxy'].get(side)
            if (isinstance(side_read,dict) and type(side_read.get('near_support')) is bool and
                    type(side_read.get('gap_m')) in (int,float) and abs(side_read['gap_m'])<.45):
                floor[side]={k:side_read[k] for k in ('gap_m','near_support')}
        margin=support.get('hip_support_margin_m')
        if floor and (margin is None or type(margin) in (float,int) and math.isfinite(margin) and abs(margin)<1.):
            seen['whole_support']={'floor_proxy':floor,'hip_support_margin_m':margin,'force_or_pressure':None}
            ctx=stance_state(support.get("stance_state"))
            if ctx is not None:seen["whole_support"]["stance_state"]=ctx
    body=raw.get('free_body')
    if isinstance(body,dict) and type(body.get('heading')) in (int,float) and math.isfinite(body['heading']):
        seen['free_body']={'heading':body['heading']}
    if isinstance(raw.get("scene_survey"),dict):
        seen["scene_awareness"]=scene_snapshot(seen,raw["scene_survey"])
    if raw.get('ocular_actuation') is True:seen['ocular_actuation']=True
    return seen

def observed_route(seen):
    return next((x['route_observed'] for x in seen['visible'] if
                 x.get('route_observed') in ('clear', 'blocked', 'unverified')), 'unknown')

def route_reobserved(memory, seen):
    outcome=memory.get("evidence") or {}
    world=outcome.get("world") or {}
    return (memory.get("world_status")=="path_interrupted"
            and memory.get("place")==seen["place"]
            and bool(world.get("obstacle_observed"))
            and any(o.get("id")==memory.get("object") and o.get("route_observed")=="clear"
                    for o in seen["visible"]))


class IndependentGhost(EmbodiedGhost):
    def __init__(self, path, *, at_ms=None):
        super().__init__(path, at_ms=at_ms, resume_elapsed=False)
        self.experience=ExperienceIndex(self.memory.db)
        self.views=ViewMemory(self.memory.db)
        self.object_words=ObjectWords(self.memory.db)
        self.proprioception=BodyLearning(self.memory.db)
        self.whole=WholeBody(self.memory.db)
        self.learn_body=True
        self.object_attunement=ObjectAttunement(self.memory.db)
        self.surface_appraisal=SurfaceAppraisal(self.memory.db)
        self.last_scene=None
        self.scene_tracks=SceneTracks()
        self.interrupted_goal=None
        db=self.memory.db
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS independent_outcome(
                       slot INTEGER PRIMARY KEY CHECK(slot=1), payload TEXT NOT NULL)""")
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS independent_body_experience(
                       room TEXT NOT NULL, target TEXT NOT NULL, intended TEXT NOT NULL,
                       at_ms INTEGER NOT NULL, payload TEXT NOT NULL,
                       PRIMARY KEY(room,target,intended))""")
            db.execute("""CREATE TABLE IF NOT EXISTS independent_change(
                       id TEXT PRIMARY KEY, at_ms INTEGER NOT NULL, room TEXT NOT NULL, evidence TEXT NOT NULL)""")
        row=db.execute("SELECT payload FROM independent_outcome WHERE slot=1").fetchone()
        self.last_body=json.loads(row[0]) if row else None
        self.proposal=None

    def pick(self, seen, at):
        # Existing Heart, relationship, recovery and safety remain in charge.
        original_focus=self.focus
        d=super().pick(seen, at)
        if isinstance(self.proposal,OwnIntent):
            return self.handoff(seen,at,d,original_focus)
        if d['intent'] in {'sleep','drowsy','protective_hold','cart_avoid','cart_watch'}:
            return {**d, 'choice_source':'ghost_internal_priority'}
        memory=self.last_body or {}
        # A failed approach in one room is experience, not a current obstruction
        # in a different room whose object happens to share a display ID.
        if memory.get('place', 'akari-room') != seen['place']:
            memory={}
        reopened=route_reobserved(memory,seen)
        if (not reopened and not seen.get('free_body') and d['intent']=='approach' and memory.get('verb')=='approach'
                and memory.get('object')==d['object'] and memory.get('world_status') in UNAVAILABLE):
            self.focus=None
            d={**d,'intent':'inspect','reason':'change_how_i_observe_after_failed_approach'}
        if d['intent']=='approach' and ('room_heading' in seen or not self.can_approach(seen,d['object'])):
            if self.focus:self.focus.purpose='inspect'
            d={**d,'intent':'inspect','reason':'inspection_without_approach_until_clear'}
        idea, rejection=validate(self.proposal, seen['visible'], {} if reopened else memory,
                                 mobility='room_heading' in seen)
        stale={v['object'] for v in seen.get('view_history',())
               if v['status']=='no_new_visual_evidence' and v['looks_from_same_view']>=2}
        stalled=((d['intent']=='inspect' and d['object'] in stale) or
                 (d['intent']=='wait' and idea and idea.verb=='inspect' and idea.target in stale))
        if (idea and idea.verb=='sense_body' and 'room_heading' in seen
                and seen.get('own_body_sense',{}).get('motor_available') is True
                and not d.get('stopped') and seen['brain_context']['priority']!='human_safety'):
            self.focus=None
            return {'intent':'sense_body','object':'','purpose':idea.purpose,'choice_source':'brain_ghost'}
        if idea and idea.verb=='change_view':
            if not d.get('stopped') and seen['brain_context']['priority']!='human_safety':
                # Preserve the purpose even if the body cannot move.
                self.focus=None
                return {'intent':'change_view','object':idea.target,'purpose':idea.purpose,
                        'choice_source':'brain_ghost'}
            idea,rejection=None,'viewpoint_deferred_for_safety_or_withdrawal'
        if stalled and not d.get('stopped'):
            # Retire only this way of looking. No alternative is invented by
            # the runner, and a fresh observation can make this focus useful.
            if (idea and idea.verb in {'inspect','approach'} and
                    (idea.verb=='approach' or idea.target not in stale) and
                    at>=self.deferred.get(idea.target,0) and
                    (idea.verb!='approach' or self.can_approach(seen,idea.target)) and
                    seen['brain_context']['priority']!='human_safety'):
                self.focus=Focus(idea.target,at,'inspect',seen['place'])
                return {'intent':idea.verb,'object':idea.target,'purpose':idea.purpose,
                        'reason':'reconsidered_after_no_new_visual_evidence','choice_source':'brain_ghost'}
            self.focus=None
            return {'intent':'wait','object':'','stopped':original_focus.object if original_focus else None,
                    'purpose':idea.purpose if idea and idea.verb=='wait' else '',
                    'reason':'same_view_yielded_no_new_evidence','choice_source':'ghost_reassesses_its_own_goal'}
        if original_focus and (d.get('stopped') or d['intent']=='wait' or d['object']==original_focus.object):
            return {**d,'choice_source':'ghost_reassesses_its_own_goal'}
        if idea and idea.verb=='wait':
            # A thoughtful pause is possible, but inference cannot suppress a
            # drive Ghost has reason to act on.
            if d['intent']=='wait' or self.runtime.curiosity<.48:
                self.focus=None
                return {'intent':'wait','object':'','purpose':idea.purpose,
                        'reason':'chosen_pause','choice_source':'brain_ghost'}
        if idea and idea.verb!='wait':
            # A body failure blocks repeating locomotion, not a deliberate look
            # made from the safe position where the body stopped.
            stationary_reconsider=(idea.verb=='inspect' and memory.get('object')==idea.target
                                   and memory.get('verb')=='approach' and memory.get('world_status') in UNAVAILABLE)
            eligible=((stationary_reconsider or at>=self.deferred.get(idea.target,0))
                      and idea.target!=self.last_completed and self.runtime.curiosity>=.40)
            if eligible and (idea.verb!='approach' or self.can_approach(seen,idea.target)):
                self.focus=Focus(idea.target,at,'inspect',seen['place'])
                return {'intent':idea.verb,'object':idea.target,'purpose':idea.purpose,
                        'reason':'self_formulated_purpose_accepted_by_ghost','choice_source':'brain_ghost'}
        return {**d, 'choice_source':'ghost','brain_proposal_rejected':rejection or 'ghost_preference'}


    def handoff(self, seen, at, guard, original_focus):
        intent=self.proposal
        def held(state):
            self.focus=None
            # A neutral transport frame keeps Godot's observations flowing.
            # Not an AKARI-chosen wait; the receipt keeps the attempted method.
            record=intent.receipt(state)
            blocked=blocked_evidence(intent,state,seen)
            if blocked is not None:
                record['block_evidence']=blocked
            return {'intent':'wait','object':'','choice_source':'nerva_handoff',
                    'purpose':intent.purpose or '', 'intent_handoff':record}
        if guard['intent'] in {'sleep','drowsy','protective_hold','cart_avoid','cart_watch'}:
            return {**guard,'choice_source':'ghost_internal_priority',
                    'intent_handoff':intent.receipt('guard_intervened')}
        if seen['brain_context']['priority']=='human_safety':
            return held('human_safety_hold')
        body=seen.get('own_body_sense') or {}
        decision,state=bind_own_intent(intent,seen['visible'],body.get('motor_available') is True,
                                       continuation=seen.get('interrupted_goal'),eye_ready=seen.get('ocular_actuation') is True)
        if decision is None:
            return held(state)
        if decision['intent']=='inspect':
            target=decision['object']
            if at<self.deferred.get(target,0):
                return held('target_temporarily_unavailable')
            self.focus=(original_focus if original_focus and original_focus.object==target
                        and original_focus.room==seen['place'] else Focus(target,at,'inspect',seen['place']))
        else:
            self.focus=None
        return {**decision,'choice_source':'brain_ghost','intent_handoff':intent.receipt(state)}

    def measured_body_history(self, seen):
        """Past physical results, only for something observed again now."""
        targets={o["id"] for o in seen["visible"] if o.get("visibility")=="visible"}
        out=[]
        for (target,raw) in self.memory.db.execute(
                "SELECT target,payload FROM independent_body_experience WHERE room=? "
                "ORDER BY at_ms DESC,rowid DESC LIMIT 24",(seen["place"],)):
            if target not in targets:continue
            out.append(json.loads(raw))
            if len(out)>=2:break
        return out

    def room_history(self, seen):
        """Match experienced changes to current observations without relabeling them."""
        visible={o["id"] for o in seen["visible"]}
        rows=self.memory.db.execute("""SELECT evidence FROM independent_change WHERE room=?
            ORDER BY at_ms DESC,rowid DESC LIMIT 10""",(seen["place"],))
        history=[]
        reported=set()
        for (raw,) in rows:
            past=json.loads(raw)
            world=past.get("world") or {}
            prop=world.get("obstacle_observed")
            if not isinstance(prop,dict) or not prop.get("id") or prop["id"] in reported:
                continue
            reported.add(prop["id"])
            history.append({"when":"previously_observed", "event":world["event"],
                "object":prop["id"],"seen_now":prop["id"] in visible,"optics_then":prop.get("optics"),
                "body_intervention_then":past.get("intervention")})
        return history[:3]

    def receive(self, body):
        if self.pending and self.pending[2].get('intent')=='reach_speaker':
            if speaker_effect(self.pending[2],body,'none_reported') is None:
                return False
            self.pending=None
            return True
        if self.pending and self.pending[2].get('intent')=='step_effect':
            if step_effect(self.pending[2],body,'none_reported') is None:
                return False
            self.pending=None
            return True
        if self.pending and self.pending[2].get('intent')=='body_effect':
            command=self.pending[2]
            if (body.get('object')!=command['object'] or
                    endpoint_effect(command,body,'none_reported') is None):
                return False
            self.pending=None
            return True
        if self.pending and self.pending[2].get('intent')=='change_view':
            d=self.pending[2]
            if (body.get('id')!=d['id'] or body.get('object')!=d['object'] or
                body.get('constraints_ok') is not True or body.get('world_status') not in
                {'viewpoint_guarded','viewpoint_shifted','viewpoint_unavailable'}):
                return False
            self.pending=None
            return True
        live=body.get('daily_motion') or {}
        revision=live.get('revision') or {}
        if body.get('world_status')=='purpose_revised' and self.pending is not None:
            decision=self.pending[2]
            if (body.get('id')!=decision['id'] or body.get('object')!=decision['object']
                    or decision['intent']!='approach' or body.get('constraints_ok') is not True
                    or live.get('guard') is not False or revision.get('action') not in {'observe','withdraw'}
                    or (body.get('locomotion') or {}).get('settled') is not True):
                return False
            if self.focus:
                if revision['action']=='observe':
                    self.focus.purpose='inspect'
                else:
                    self.focus=None
            self.pending=None
            return True
        free=body.get('free_motion')
        if free and self.pending is not None and self.pending[2]['intent']=='approach':
            decision=self.pending[2]
            if (body.get('id')!=decision['id'] or body.get('object')!=decision['object']
                    or body.get('constraints_ok') is not True
                    or free.get('result') not in ('stepped','arrived','blocked','body_unavailable')):
                return False
            distance=free.get('distance',0.)
            if type(distance) not in (float,int) or not math.isfinite(distance) or not 0.<=distance<=.40:
                return False
            if free['result']=='arrived':
                if distance>.025 and free.get('footfalls',0)>=1:
                    self.outcome_affect('approached',{'distance_advanced_m':distance})
                    self.heart.observe(HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms))
                if self.focus:self.focus.purpose='inspect'
                self.runtime.last_meaningful_ms=self.runtime.elapsed_ms
            elif free['result']=='blocked':
                self.outcome_affect('path_interrupted',{'distance_advanced_m':free.get('distance',0.)})
                self.heart.observe(HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms))
            elif free['result']=='stepped' and free.get('distance',0.)>.025:
                self.runtime.last_meaningful_ms=self.runtime.elapsed_ms
            self.pending=None
            return True
        return super().receive(body)

    @staticmethod
    def can_approach(seen,target):
        return (seen['brain_context']['priority']!='human_safety' and
                any(o['id']==target and o.get('route_observed')=='clear' for o in seen['visible']))

async def decide(ghost, brain, seen, previous, uid, *, body_request=None):
    # Perceptual experience belongs to AKARI, not the rehearsal flag.
    seen['object_notices']=ghost.object_attunement.look(seen,ghost.runtime)
    surface_appraisal=ghost.surface_appraisal.look(seen,ghost.runtime)
    seen['view_history']=ghost.views.current(seen)
    context = {'kind': 'autonomous_observation', 'path': observed_route(seen),
               'autonomous_observation': {
                   'place': seen['place'],
                   'visible': [{k:o[k] for k in ('id','kind','distance','visible_form','meaning_unknown','route_observed','detail','bearing_rad','relative_m','public_call','brightness','observed_approach_m_s','observed_lateral_speed_m_s','optics','surface_observation','visual_offset_rad') if k in o}
                               for o in seen['visible']][:12],
                   'people_observation':ghost.scene_tracks.update(seen),
                   'heart': {k:round(getattr(ghost.runtime,k), 3)
                             for k in ('mood','curiosity','attention','sleepiness','comfort')},
                   'previous_body': previous,
                   'measured_body_history':ghost.measured_body_history(seen),
                   'recalled_observations':ghost.experience.relevant(seen),
                   'prior_room_changes':ghost.room_history(seen),
                   'previous_route_observed_clear_now':route_reobserved(previous or {},seen),
                   'object_recognition':seen.get('object_notices',[]),
                   'felt_surface_appraisal':surface_appraisal,
                   'taught_object_candidates':ghost.object_words.candidates(seen),
                   'current_focus': ghost.focus.object if ghost.focus else None}}
    # Reconsider a physically verified interruption with current observation
    # and current Heart. The previous target is history, never a motion input.
    interrupted=ghost.interrupted_goal
    if interrupted and interrupted["place"]==seen["place"] and 0<seen["step"]-interrupted["frame"]<=8:
        caller=next((o for o in seen["visible"] if o.get("id")==interrupted["target"]
                     and o.get("kind")=="person" and o.get("call_binding")=="same_text_sender"),None)
        state={"target_previous":interrupted["target"],"purpose_previous":interrupted["purpose"],
               "result_previous":"physically_stopped_before_arrival",
               "current_speaker_ref":caller["id"] if caller else None}
        context["autonomous_observation"]["interrupted_goal"]=state
        seen["interrupted_goal"]=state
    elif interrupted:
        ghost.interrupted_goal=None
    if "scene_awareness" in seen and seen["scene_awareness"]["sampled_floor"]:
        # Physical facts go through an evidence-only read before planning.
        # This neither chooses a movement nor equates a visible sample with a route.
        scene=seen["scene_awareness"]
        if seen.get("place")=="akari-bedroom-v01":
            # Pass the actual sensory samples, not a selection by a second model
            # call. Deciding what's relevant belongs to this AKARI's Brain.
            context["autonomous_observation"]["current_scene_evidence"]={
                "sampled_floor":scene["sampled_floor"],
                "supported_feet":scene["supported_feet"],
                "perception_limits":scene["perception_limits"]}
        else:
            evidence=await asyncio.to_thread(read_scene,brain,scene)
            context["autonomous_observation"]["current_scene_evidence"]=evidence
    if body_request is not None:
        context['addressed']=True
    try:
        memo = await asyncio.to_thread(brain.review,seen,context,{})
    except InvalidBrainReview:
        # Do not infer a body goal without a valid review. Let Ghost and
        # Character keep observing and try the next fresh observation.
        # An observed human obstruction remains a safety priority.
        seen['brain_context']={'priority':'human_safety' if context['path']=='occupied' else 'clarify',
                               'summary':'No verified Brain priority this frame.'}
        ghost.proposal=OwnIntent(None,None,hold='brain_review_unavailable')
        try:
            answer=ghost.dispatch(seen,max(wall_ms(),ghost._event_wall),uid)
            ghost.last_scene=seen
            return answer
        finally:
            ghost.proposal=None
    seen['brain_context'] = {'priority': memo['priority'], 'summary': memo['summary']}
    packet=context['autonomous_observation']
    packet['observed_priority']=memo['priority']
    if 'room_heading' in seen:
        packet['body_heading_deg']=seen['room_heading']
        packet['view_history']=seen['view_history']
        packet['embodied_experience_count']=ghost.proprioception.samples()
        packet['own_body_sense']=seen.get('own_body_sense')
        packet['body_sense_limits']={'floor_contact':None,'load_or_pressure':None}
        packet['estimated_support']=seen.get('whole_support')
        packet['whole_body_experience_count']=ghost.whole.count()
    actor=getattr(ghost,"step01_room",None) if body_request is None else None
    if actor is None and getattr(ghost,"step01_room",None):
        ghost.step01_room.pending=None
    feedback_ready=(actor.think(seen,packet["heart"],packet) if actor is not None else False)
    if body_request is not None:
        # Operator-directed checking is separate from self-initiated action.
        engine=lambda data:formulate_body_request(brain,data,body_request)
    elif hasattr(brain,'form_purpose'):
        engine=brain.form_purpose
    elif 'room_heading' in seen:
        engine=lambda data:formulate_own_intent(brain,data,natural=seen.get('ocular_actuation') is True)
    else:
        engine=lambda data:propose(brain,data)
    draft=await asyncio.to_thread(engine,packet)
    if actor is not None and isinstance(draft,OwnIntent):
        candidates=[draft]
        if feedback_ready and draft.valid and draft.purpose and memo['priority']!='human_safety':
            contrast={**packet,"own_candidate_open_to_revision":draft.receipt("considered_not_executed"),
                       "trial_design":"Consider another way to reach the same purpose if genuinely useful; keep the first if evidence supports it."}
            alt=await asyncio.to_thread(engine,contrast)
            if isinstance(alt,OwnIntent) and alt!=draft and alt.purpose==draft.purpose:
                candidates.append(alt)
        draft=actor.choose(uid,candidates)
    ghost.proposal=draft
    try:
        answer=ghost.dispatch(seen,max(wall_ms(),ghost._event_wall),uid)
        ghost.last_scene=seen
        return answer
    finally:
        ghost.proposal=None

async def receive_ongoing(port, app, brain, ghost, seen, command, deadline):
    """A fresh percept goes to the same AKARI while Character is still active."""
    task=None
    latest=None
    proposed=None

    def start(event):
        nonlocal task, proposed
        if event['seq']<=1 or event.get('target')!=command['object']:
            return
        if any(type(event.get(k)) is not bool for k in ('target_visible','route_clear','is_moving')):
            return
        elapsed=event.get('observed_s')
        travel=event.get('traveled_m')
        if (type(elapsed) not in (int,float) or not 0.<=elapsed<=20.
                or type(travel) not in (int,float) or not -1.<=travel<=2.):
            return
        target=next((o for o in seen['visible'] if o.get('id')==command['object']), None)
        # Absence of new coordinates is not permission to carry the old ones forward.
        visible=[{'id':target['id'],'kind':target.get('kind','unknown'),'visibility':'visible',
                  'route_observed':'clear' if event['route_clear'] else 'blocked'}] if target and event['target_visible'] else []
        fresh=event.get('target_relative_m')
        if visible and numbers(fresh,3,30.):
            visible[0]['relative_m']=fresh
        prop=event.get('observed_prop')
        if isinstance(prop,dict) and prop.get('visibility')=='visible' and isinstance(prop.get('id'),str):
            visible+=observation({'visible':[prop]},command['step'])['visible']
        packet={'place':seen['place'],'visible':visible,'current_purpose':command.get('purpose',''),
                'heart':{k:round(getattr(ghost.runtime,k),3) for k in ('curiosity','attention','sleepiness','comfort')},
                'recalled_observations':ghost.experience.relevant({**seen,'visible':visible}),
                'prior_room_changes':ghost.room_history({**seen,'visible':visible}),
                'motion_observation':{k:event[k] for k in ('target_visible','route_clear','is_moving','traveled_m','observed_s')}}
        packet['motion_observation']['target_current_relative_m']=visible[0].get('relative_m') if target and event['target_visible'] and visible else None
        packet['motion_observation']['last_full_frame_relative_m_not_current']=target.get('relative_m') if target else None
        engine=brain.form_purpose if hasattr(brain,'form_purpose') else lambda data:propose(brain,data)
        task=asyncio.create_task(asyncio.to_thread(engine,packet))
        proposed=(event['seq'],visible)

    events=port.action_events(app,command,deadline)
    nxt=asyncio.create_task(anext(events))
    try:
        while True:
            ready,_=await asyncio.wait({nxt,*([task] if task else [])},return_when=asyncio.FIRST_COMPLETED)
            if nxt in ready:
                kind,data=nxt.result()
                if kind=='finish':
                    return data
                latest=data
                nxt=asyncio.create_task(anext(events))
                if not task:
                    start(data)
            if task and task in ready:
                seq,visible=proposed
                try:
                    idea,_=validate(task.result(),visible,{})
                except (ValueError,KeyError,TypeError,OSError,RuntimeError):
                    idea=None
                task=None
                if latest['seq']!=seq:
                    start(latest)
                    continue
                if ghost.pending is None or ghost.pending[2]['id']!=command['id']:
                    continue
                # Ghost protects the current intent unless the new evidence
                # & its own state support the proposed change; no motor pose.
                target_visible=any(o.get('id')==command['object'] for o in visible)
                if idea and (not target_visible or (command['intent']=='approach' and not latest['route_clear'])
                             or (idea.verb=='inspect' and idea.target!=command['object'] and ghost.runtime.curiosity>=.55)
                             or ghost.runtime.sleepiness>=.65):
                    action={'wait':'withdraw','inspect':'observe'}.get(idea.verb)
                    if action:
                        request={'id':command['id'],'step':command['step'],'seq':seq,'action':action}
                        if action=='observe':
                            request['observed_target']=idea.target
                        await port.send('daily_motion_revision',request)
    finally:
        if task:
            task.cancel()
            await asyncio.gather(task,return_exceptions=True)
        if not nxt.done():
            nxt.cancel()
            await asyncio.gather(nxt,return_exceptions=True)
        await events.aclose()

def allows_desk_talk(command, seen, *, unsolicited=True):
    """Replies can wait on safety; an initiative also respects rest."""
    if (command["intent"] in {"protective_hold", "cart_avoid", "cart_watch", "yield"}
            or seen.get("brain_context", {}).get("priority") == "human_safety"):
        return False
    return not unsolicited or command["intent"] in {"wait", "inspect", "approach", "sense_body", "acknowledge"}


def accept(ghost, body, command):
    if (body.get('id') != command['id'] or body.get('step') != command['step'] or
        body.get('constraints_ok') is not True):
        raise RuntimeError('Did not receive a verified result for the active intent')
    receipt=outcome_evidence(command,body)
    feedback=for_ghost(body,receipt)
    if body.get('object')!=command.get('object') or not ghost.receive(feedback):
        raise RuntimeError('Did not receive a verified result for the active intent')
    at=max(wall_ms(),ghost._event_wall)
    change=receipt.get('motion_revision') or {}
    if change.get('action')=='observe' and change.get('observed_target'):
        # Keep AKARI's choice as an unfinished intent. The next fresh
        # observation must still show it before NERVA is told to look.
        ghost.focus=Focus(change['observed_target'],at,'inspect',(ghost.last_scene or {}).get('place','akari-room'))
    observation_state=None
    if (ghost.last_scene is not None and receipt['intervention']=='none_reported'
            and command.get('choice_source')!='nerva_handoff'):
        observation_state=ghost.views.observe(ghost.last_scene,command,feedback,at)
        ghost.object_words.inspect(ghost.last_scene,command,feedback,at)
        ghost.experience.remember(ghost.last_scene,command,feedback,at)
        if ghost.object_attunement.remember(ghost.last_scene,command,feedback):
            print(f'物の経験を記憶 | {command["step"]+1} | 視線を合わせて確かめた特徴',flush=True)
    ghost.checkpoint(at_ms=at)
    summary={k:v for k,v in feedback.items() if k in RESULT_FIELDS}
    summary['evidence']=receipt
    measured_gaze=gaze_readback(command,body,receipt['intervention'])
    if measured_gaze is not None:
        summary['head_orientation']=measured_gaze
    effect=(inspection_effect(command,body,receipt['intervention']) or
            endpoint_effect(command,body,receipt['intervention']) or
            step_effect(command,body,receipt['intervention']) or
            speaker_effect(command,body,receipt['intervention']))
    if effect is not None:
        summary['intent_effect']=effect
        if ghost.surface_appraisal.confirm(ghost.last_scene or {},command,effect,receipt['intervention']):
            summary['surface_inspection_remembered']=True
    if command.get("intent")=="reach_speaker" and effect:
        if (effect.get("state")=="blocked" and effect.get("reason")=="speaker_lost"
                and receipt.get("intervention")=="safety_interlock"
                and ghost.last_scene and ghost.last_scene.get("step")==command["step"]):
            previous_target=next((o for o in ghost.last_scene["visible"] if o.get("id")==command["object"]
                                  and o.get("call_binding")=="same_text_sender"),None)
            if previous_target is not None:
                ghost.interrupted_goal={"place":ghost.last_scene["place"],"frame":command["step"],
                                        "target":command["object"],"purpose":"Reach the person who was observed calling."}
        elif effect.get("state")=="achieved":
            ghost.interrupted_goal=None
    if (command.get("intent")=="wait" and command.get("choice_source")=="brain_ghost"
            and ghost.last_scene and ghost.last_scene.get("interrupted_goal")):
        # A pause is a decision, not a fabricated body failure; no route replay.
        summary["reconsidered_interrupted_goal"]=True
    hand_surface=hand_contact_readback(command,body,ghost.last_scene or {},receipt["intervention"])
    if hand_surface:
        summary["hand_surface_evidence"]=hand_surface
    measured_hand=physical_hand_readback(command,body,receipt["intervention"])
    if measured_hand is not None:
        summary["physical_hand_evidence"]=measured_hand
    joint_readback=joint_sense_readback(command,body,receipt['intervention'])
    if joint_readback is not None:
        summary['joint_sense']=joint_readback
    if command.get('intent') in {'sense_body','change_view'}:
        if command.get('whole_trial') is not None:
            seen_body=ghost.whole.observe(command['id'],command['whole_trial'],feedback.get('whole_sample'),
                                         ghost.learn_body and receipt['intervention']=='none_reported')
            if seen_body is not None:
                summary['whole_body_experience']={**seen_body,'internal_goal_m':command.get('learning_effect_goal')}
        inputs=command.get('motor_sample')
        received=feedback.get('body_sample')
        actual=ghost.proprioception.observed(received,inputs)
        if actual and receipt['intervention']=='none_reported':
            prediction=ghost.proprioception.predict(actual[0])
            saved=ghost.learn_body and ghost.proprioception.remember(command['id'],received,inputs)
            summary['proprioception']={'angles_rad':actual[0],'hand_shift_m':actual[1],
                                      'prediction_before':prediction,'saved':saved,
                                      'effect_goal_m':command.get('learning_effect_goal'),
                                      'retained_samples':ghost.proprioception.samples()}
    if command.get('intent')=='change_view':
        from nerva.viewpoint_evidence import result as viewpoint_result
        summary['viewpoint']=viewpoint_result(command,feedback,summary.get('whole_body_experience'),
                                             receipt['intervention']=='none_reported')
    if observation_state:
        summary['inspection_progress']=observation_state['progress']
    if isinstance(feedback.get('inspected_detail'),str) and feedback['inspected_detail'] in {'marks_out_of_range','marks_in_range'}:
        summary['observed_detail']=feedback['inspected_detail']
    summary.update(place=(ghost.last_scene or {}).get('place','akari-room'),verb=command['intent'],purpose=command.get('purpose',''),
                   choice_source=command.get('choice_source','ghost'))
    if 'intent_handoff' in command:
        handoff=command['intent_handoff']
        summary['intent_handoff']={**handoff,'character_frame':summary['world_status'],
            'issued_body_intent':handoff['state']=='dispatched' and command['intent']!='wait'}
        if command.get('intent')=='step_effect':
            summary['intent_handoff']['motor_execution']={
                'step_no_controller':'not_executed_no_controller',
                'step_guarded':'blocked',
                'step_settled':'motion_measured',
                'step_incomplete':'attempted_not_achieved',
            }.get(summary['world_status'],'unconfirmed')
        if command.get('choice_source')=='nerva_handoff':
            summary.update(world_status=handoff['state'],verb=None)
    learner=getattr(ghost,"step01_room",None)
    if learner is not None and learner.learn(command,receipt,effect):
        summary["step01_experience_learned"]=True
    with ghost.memory.db as db:
        db.execute("INSERT OR REPLACE INTO independent_outcome VALUES (1,?)",
                   (json.dumps(summary,ensure_ascii=False),))
        handoff=summary.get("intent_handoff") or {}
        if (effect and effect.get("eyes") and effect.get("state") in {"achieved","not_achieved"}
                and receipt["intervention"]=="none_reported"
                and summary["choice_source"]=="brain_ghost" and "kim_request" not in handoff
                and summary.get("place") and effect.get("target")):
            # Only measured effects are experiences. Idle transport, identity,
            # intent text, and unsupported commands must not overwrite one.
            measured={**effect,"origin":"past_own_body_measurement"}
            db.execute("INSERT INTO independent_body_experience VALUES (?,?,?,?,?) "
                       "ON CONFLICT(room,target,intended) DO UPDATE SET at_ms=excluded.at_ms,payload=excluded.payload",
                       (summary["place"],effect["target"],effect["intended"],at,
                        json.dumps(measured,ensure_ascii=False,allow_nan=False)))
            db.execute("DELETE FROM independent_body_experience WHERE rowid IN "
                       "(SELECT rowid FROM independent_body_experience ORDER BY at_ms DESC,rowid DESC LIMIT -1 OFFSET 96)")
        if (receipt['intervention']!='none_reported'
                or receipt['world']['event'] in {'route_interrupted','premise_changed'}
                or receipt['motion_revision'] is not None
                or receipt['ghost']['withdrawn_target'] is not None):
            db.execute("INSERT OR IGNORE INTO independent_change VALUES (?,?,?,?)",
                       (command['id'],at,summary['place'],json.dumps(receipt,ensure_ascii=False)))
            db.execute("""DELETE FROM independent_change WHERE id IN
                (SELECT id FROM independent_change ORDER BY at_ms DESC,rowid DESC LIMIT -1 OFFSET 128)""")
    ghost.last_body=summary
    return summary

def inbox_step(folder, brain):
    with Inbox(folder) as inbox:
        return inbox.dispatch(brain)

def voice_step(folder, ipc, style, factory):
    with Inbox(folder) as box:
        return prepare_next(box, ipc, style, factory)

def work_step(folder):
    desk=WorkDesk(folder)
    try:return desk.step()
    finally:desk.close()

async def work_loop(folder, stop, interval=1.):
    # File review is independent of Brain model latency or body animation.
    while not stop.is_set() and not (folder/'STOP').exists():
        update=await asyncio.to_thread(work_step,folder)
        if update:print(f"Work {update[0]} | {update[1]}",flush=True)
        try:await asyncio.wait_for(stop.wait(),timeout=interval)
        except TimeoutError:pass

async def work_only(folder):
    stop=asyncio.Event()
    loop=asyncio.get_running_loop()
    for sig in (signal.SIGINT,signal.SIGTERM):loop.add_signal_handler(sig,stop.set)
    await work_loop(folder,stop)

def daily_body_result(ghost, command, result):
    """Physical readback only. The avatar motion is not evidence of Kim's response."""
    if (not command.get('social_expression') or result.get('id')!=command['id']
            or result.get('step')!=command['step'] or result.get('constraints_ok') is not True):
        return False
    measured=result.get('social_peak_rad')
    if type(measured) not in (int,float) or not math.isfinite(measured) or not 0<=measured<=.5:
        return False
    at=max(wall_ms(),ghost._event_wall)
    outcome='positive' if measured>=.01 else 'adverse'
    event=SemanticEvent(command['id']+'-social-body','own_social_expression',at)
    if ghost.memory.db.execute('SELECT 1 FROM accepted WHERE event_id=?',(event.event_id,)).fetchone():
        return False
    ghost.record(event,ghost.heart.snapshot(),situation='daily_desk',outcome=outcome,
                 facts='movement_measured' if outcome=='positive' else 'movement_not_measured')
    return outcome=='positive'


async def run(folder, godot, headless, cycles, brain_factory=BrainEngine, media_factory=None,
              *, desk_project=None, desk_stream=None, rehearsal=False, motor_mode="train", free_body=False, meet_kim=False, original_room=False):
    if original_room and (rehearsal or free_body):
        raise ValueError("The original room uses the normal running mode.")
    if original_room and not all((ROOT / p).is_file() for p in ("room/room.glb","nerva/room_restore.gd")):
        raise ValueError("The private original-room files are not available. No substitute room.")
    if meet_kim and (not desk_project or rehearsal or free_body):
        raise ValueError("Kimとの初対面は通常のデスクでのみ使えます")
    rehearsal=rehearsal or free_body
    if motor_mode not in ("train", "frozen", "baseline", "off"):
        raise ValueError("Invalid local motor mode")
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
        with Inbox(folder) as box:clear_interrupted(box)
        token = secrets.token_hex(8)
        ghost = IndependentGhost(folder/'ghost.sqlite3')
        if not rehearsal and not free_body and motor_mode=="train":
            from nerva.step01_room import RoomLearning
            ghost.step01_room=RoomLearning(ghost.memory.db)
        ghost.learn_body=motor_mode=='train'
        if motor_mode=='baseline':ghost.whole.tutor=None
        walking = MotorPractice(ghost.memory.db,motor_mode,version=7)
        tracking = CartPractice(ghost.memory.db,motor_mode)
        free_practice=FreePractice(ghost.memory.db) if free_body else None
        step = 0
        status = 'failed'
        work=asyncio.create_task(work_loop(folder,stop))
        stream=sys.stdin if desk_stream is None else desk_stream
        try:
            previous = ghost.last_body  # Context only; the old motor command is never replayed.
            ipc = folder/('character-' + token)
            ipc.mkdir(mode=0o700)
            if original_room:(ipc/'restore-room').touch(mode=0o600)
            if rehearsal:
                (ipc/'heart-hud').touch(mode=0o600)
            if motor_mode in ('frozen','baseline','off'):
                (ipc/'freeze-motor').touch(mode=0o600)
            world = open_world(folder/('original-room-environment' if original_room else 'rehearsal-environment' if rehearsal else 'environment'))
            brain_options={'context_tokens':DESK_CONTEXT_TOKENS} if desk_project and brain_factory is BrainEngine else {}
            with brain_factory(folder/'local-brain.log',**brain_options) as brain:
                desk=Partner(folder,brain,ghost) if desk_project or original_room else None
                stdin_buffer=b""
                def input_waiting():
                    return bool(b"\n" in stdin_buffer or
                                (stream is not None and select.select([stream],[],[],0)[0]))
                def read_input():
                    nonlocal stream,stdin_buffer
                    if desk_stream is not None:
                        return stream.readline()
                    if b"\n" not in stdin_buffer and stream is not None:
                        chunk=os.read(stream.fileno(),4096)
                        if not chunk:stream=None
                        stdin_buffer+=chunk
                        if len(stdin_buffer)>65536:
                            stdin_buffer=b""
                            raise ValueError("入力が長すぎるよ。")
                    if b"\n" in stdin_buffer:
                        line,stdin_buffer=stdin_buffer.split(b"\n",1)
                    elif stream is None and stdin_buffer:
                        line,stdin_buffer=stdin_buffer,b""
                    else:
                        return "" if stream is None else None
                    return line.decode("utf-8",errors="strict")
                queued=[]
                if desk_project:
                    with Inbox(folder) as box:box.history(desk_project)
                if desk:
                    print(f'AKARI ｜ {desk_project or "部屋"} ｜ 同じGhostで身体とテキストが起動。',flush=True)
                async with CharacterPort(ipc) as port, _Body(godot, headless, ipc, world, rehearsal=rehearsal,free_body=free_body) as app:
                    heart_seq=0
                    last_free=None
                    free_cadence=FreeCadence()
                    last_environment=None
                    environment_text=''
                    async def take_critique():
                        if not free_practice or last_free is None:return
                        packet=port.received.pop('critique',None)
                        if (packet and packet.get('text')=='おかしい'
                                and packet.get('id')==last_free[0] and packet.get('step')==last_free[1]
                                and free_practice.critique(last_free[0])):
                            await port.send('critique_ack',{'id':last_free[0],'step':last_free[1]})
                            print('ダメ出し：おかしい（動きの指定なし）',flush=True)
                    async def show_heart(kind, extra):
                        nonlocal heart_seq
                        if not rehearsal:return
                        heart_seq+=1
                        await port.send('heart_hud',{'step':step,'seq':heart_seq,'kind':kind,
                            'levels':heart_snapshot(ghost),'extra':extra})
                    while not stop.is_set() and not (folder/'STOP').exists() and (not cycles or step < cycles):
                        lesson=None
                        body_request=None
                        if desk and not queued and input_waiting():
                            try:
                                entry=read_input()
                            except (ValueError, UnicodeError) as error:
                                entry=None
                                print(f"AKARI > {error}",flush=True)
                            if entry=="":
                                stream=None
                            elif entry is not None and entry.strip():
                                try:
                                    line=entry.strip()
                                    if not rehearsal and not free_body and line.startswith(":体 "):
                                        body_request=line[3:].strip()
                                        if not body_request or len(body_request)>240 or any(ord(c)<32 for c in body_request):
                                            body_request=None
                                            raise ValueError("身体への指示は240字以内の1行で入力してね。")
                                    else:
                                        lesson=lesson_input(line) if not rehearsal else None
                                        if lesson is None:
                                            if desk_project or line.startswith(":project "):
                                                desk_project=handle_input(desk,desk_project,line,present=queued.append)
                                            elif line.startswith(":"):
                                                raise ValueError("この部屋では作業資料を開いていません。扱うには登録済みのプロジェクトを選んでください。")
                                            else:
                                                response=desk.room_conversation(line)
                                                if response:queued.append(response)
                                except (ValueError,MemoryUnavailable) as error:
                                    print(f"AKARI > {error}",flush=True)
                        intake = await asyncio.to_thread(inbox_step, folder, brain)
                        if intake: print(f'Brain | {intake}', flush=True)
                        if stop.is_set() or (folder/'STOP').exists(): break
                        raw = await port.incoming(app, 'seen', lambda d:d.get('step')==step, deadline=25 if free_body else 10)
                        if raw.get('cue') is not None:
                            raise RuntimeError('Independent runtime rejects directed action cues')
                        seen = observation(raw, step)
                        if lesson:
                            now=max(wall_ms(),ghost._event_wall)
                            kind,word=lesson
                            if kind=='describe':
                                line,record=ghost.object_words.offer(seen,now)
                                queued.append({'text':line,'described_object':record,'object_lesson':True})
                            elif kind=='recall':
                                queued.append({'text':ghost.object_words.recall(seen),'object_lesson':True})
                            else:
                                learned_word=ghost.object_words.taught(word,seen,now)
                                line=(f"「{word}」だね。今見えている特徴と一緒に覚えたよ。" if learned_word
                                      else "どの物の名前か確かめたい。先に見えた特徴を聞いてね。")
                                queued.append({'text':line,'object_lesson':True})
                        area={'workroom':'作業室','passage':'通路','storage':'倉庫'}.get(seen['place'],seen['place'])
                        hud={'condition':area,'senses':['vision'] if seen['visible'] else []}
                        if free_body:
                            visitor=next((x for x in seen['visible'] if x.get('kind')=='person'),None)
                            fixture_signal=next((x.get('visible_form') for x in seen['visible']
                                if str(x.get('visible_form','')).startswith('fixture_indicator_')),None)
                            world_read=(('不在' if visitor is None else ('移動中' if abs(visitor.get('observed_lateral_speed_m_s',0.))>.05 else 'その場にいる')),
                                        ('点灯' if fixture_signal=='fixture_indicator_lit' else '消灯'))
                            if world_read!=last_environment:
                                environment_text=f'人：{world_read[0]} ／ 器具：{world_read[1]}'
                                print(f'稽古場の観測 | {step+1} | {area} | {environment_text}',flush=True)
                                last_environment=world_read
                            hud['environment']=environment_text
                        before_heart=heart_snapshot(ghost) if free_body else {}
                        await show_heart('observed',hud)
                        await take_critique()
                        command = await decide(ghost, brain, seen, previous, f'{token}-{step}',body_request=body_request)
                        await take_critique()
                        if command.get('body_sense_part') or command.get('endpoint_effect'):
                            command={**command,'body_sense_enabled':not rehearsal and motor_mode!='off'}
                        if not rehearsal and command['intent'] in {'sense_body','change_view'} and motor_mode!='off' and not command.get('body_sense_part'):
                            if seen.get('whole_support'):
                                values,goal=ghost.whole.plan(seen["whole_support"].get("stance_state"), seeking_view=command["intent"]=="change_view") if ghost.learn_body else (ghost.whole.explore(),None)
                                command={**command,'whole_trial':values}
                                if goal is not None:command['learning_effect_goal']=goal
                            elif command['intent']=='sense_body':
                                # If support is absent, do not substitute a guided walk.
                                keys,aim=ghost.proprioception.plan() if ghost.learn_body else (ghost.proprioception.explore(),None)
                                command={**command,'motor_sample':keys}
                                if aim is not None:command['learning_effect_goal']=aim
                        free_plan=free_practice.choose(seen,command) if free_practice else None
                        if free_plan:
                            command={**command,'free_stride':{k:free_plan[k] for k in ('turn','length')}}
                        notices=seen.get('object_notices',[])
                        if notices:
                            n=notices[0]
                            word={'unexamined':'まだ調べていない形','familiar_feature':'以前に確認した特徴',
                                  'unexpected_feature':'覚えていた特徴と違う'}[n['recognition']]
                            hud['recognition']=word
                            if n['fresh']:
                                print(f'物への関心 | {step+1} | {word} | 好奇心 {ghost.runtime.curiosity:.3f} / 注意 {ghost.runtime.attention:.3f}',flush=True)
                        hud['action']=command['intent']
                        await show_heart('choice',hud)
                        if stop.is_set() or (folder/'STOP').exists():
                            break
                        # NERVA may adapt how the intent moves; never change Ghost's intent.
                        scorer = tracking if command['intent'] in ('cart_avoid','cart_watch') else walking
                        plan = None if free_body else scorer.propose(seen, command)
                        if plan:
                            command = {**command, 'motor_practice':plan}
                        presentation = None
                        unsolicited = None
                        first_meeting = False
                        object_disclosure=None
                        is_safe_talk=allows_desk_talk(command, seen)
                        if desk and body_request is None and not queued and is_safe_talk:
                            if meet_kim and command['intent'] in ('wait','inspect'):
                                unsolicited=desk.first_meeting(input_waiting,world=seen)
                                first_meeting=unsolicited is not None
                            if unsolicited is None:
                                unsolicited=desk.initiate(input_waiting,defer=True)
                        if desk and ((queued and allows_desk_talk(command, seen, unsolicited=False)) or unsolicited):
                            from_owner=queued.pop(0) if queued else None
                            words=from_owner["text"] if from_owner else unsolicited[0]
                            if from_owner and from_owner.get('object_lesson'):
                                ghost.object_words.spoken=None
                                object_disclosure=from_owner.get('described_object')
                            act=desk.social.talk_intent(words,command['id']+'-talk',
                                                       origin='initiative' if unsolicited else 'reply')
                            try:
                                encoded=nerva_talk.pack(act)
                            except ValueError as error:
                                print(f'Character | {error}',flush=True)
                                unsolicited=None
                            else:
                                command={**command,'character_talk':encoded}
                                if (first_meeting or (command['intent']=='wait' and not command['object'])
                                        or (unsolicited and command['intent']=='inspect')):
                                    command['social_expression']=encoded["expression"]
                        if not desk and not rehearsal and (not headless or media_factory is not None):
                            if command['intent'] in ('wait','inspect','acknowledge'):
                                style = expression_style(ghost.heart.snapshot())
                                presentation = await asyncio.to_thread(voice_step,folder,ipc,style,media_factory)
                            if presentation:
                                _, packet, media, _ = presentation
                                command = {**command,'speech':[packet],'speech_media':media}
                        if stop.is_set() or (folder/'STOP').exists():break
                        await port.send('intent',{k:v for k,v in command.items() if k not in {'learning_effect_goal','intent_handoff'}})
                        duration = presentation[2].get('duration',0.) if presentation else 0.
                        deadline=min(75., max(33. if command['intent']=='reach_speaker' else 18., float(duration)+6.))
                        if not rehearsal and command['intent'] in ('approach','reach_speaker'):
                            result=await receive_ongoing(port,app,brain,ghost,seen,command,deadline)
                        else:
                            result=await port.incoming(app,'finish',lambda r:r.get('id')==command['id'],deadline=deadline)
                        await take_critique()
                        previous = accept(ghost, result, command)
                        if body_request is not None:
                            effect=previous.get('intent_effect') or {}
                            msg=effect.get('state') or previous['world_status']
                            print('Brain→Ghost→NERVA→仮義体→Ghost | '+json.dumps({
                                'request':body_request,'handoff':previous.get('intent_handoff'),
                                'result':msg,'effect':effect},ensure_ascii=False),flush=True)
                        motion=result.get('free_motion',{})
                        unassisted=(previous['evidence']['intervention']=='none_reported'
                                    and previous['evidence']['motion_revision'] is None)
                        free_saved=bool(free_plan and unassisted and free_practice.remember(command['id'],free_plan,motion))
                        if free_saved:
                            last_free=(command['id'],step)
                            print(f'自由稽古 | {seen["place"]} | {motion["result"]} | X/Z 実測 {motion["translation"]} | 歩数 {motion["footfalls"]}',flush=True)
                        await take_critique()
                        hud['body']=previous['world_status']
                        if (result.get('locomotion') or {}).get('settled') or (result.get('reflex') or {}).get('contact'):
                            hud['senses']=[*hud['senses'],'touch']
                        if free_body:
                            now_heart=heart_snapshot(ghost)
                            changes={k:round((now_heart[k]-before_heart[k])*100,2) for k in before_heart
                                if k not in ('lived_ms','usual_mood') and abs(now_heart[k]-before_heart[k])>=.0001}
                            if changes:print(f'Ghost実測 | {step+1} | {previous["world_status"]} | '+json.dumps(changes),flush=True)
                        await show_heart('body_return',hud)
                        learned = scorer.accept(plan,result,command['id']) if plan and unassisted else None
                        if learned:
                            previous['motor_learning']={k:learned[k] for k in
                                ('state','recipe','scene','safe','selected_after','upper','legs','seconds','yaw_error_rad')
                                if k in learned}
                            with ghost.memory.db as db:
                                db.execute("UPDATE independent_outcome SET payload=? WHERE slot=1",
                                           (json.dumps(previous,ensure_ascii=False),))
                        body_expressed=None
                        if "character_talk" in command:
                            displayed=nerva_talk.shown(command,result)
                            if command.get("social_expression"):
                                body_expressed=daily_body_result(ghost,command,result)
                            desk.last_character_talk=desk.social.talk_outcome(command['character_talk']['id'],displayed)
                            if displayed and object_disclosure is not None:
                                ghost.object_words.spoken=object_disclosure
                            if unsolicited and displayed:
                                if first_meeting:
                                    desk.finish_first_meeting()
                                else:
                                    desk.finish_initiative()
                            # Terminal is a diagnostic and an input channel, not
                            # a fallback output pretending the Character spoke.
                            print("Character | "+("テキスト表示確認" if displayed else "テキスト表示未確認"),flush=True)
                        if presentation:
                            rid, packet, media, expected = presentation
                            voice_status = observed(result,packet,expected,media)
                            with Inbox(folder) as box:finish(box,rid,voice_status)
                            print(f'Character | 発話 {rid} | {voice_status}', flush=True)
                            (ipc/('speech-'+rid+'.wav')).unlink(missing_ok=True)
                        ack={'step':step}
                        if rehearsal:
                            status_label={'recorded':'実測を保存','frozen':'採用済みだけ使用',
                                'excluded-environment':'遮断・反射で除外','no-readback':'有効な計測なし'}
                            if learned and learned.get('state')=='recorded' and not learned.get('safe'):
                                status_label['recorded']='安全・姿勢基準未達（候補から除外）'
                            motor_note=('設定 %s ｜ %s ｜ 採用 %s' % (learned['recipe'],
                                status_label.get(learned['state'],learned['state']),
                                learned.get('selected_after','–'))) if learned else (
                                '自由稽古の実測を保存' if free_saved else 'この動きは学習対象外')
                            if free_body:
                                cadence=free_cadence.observe(command['intent'],previous['world_status'])
                                motor_note=("自由稽古の実測を保存" if free_saved else cadence['label'])
                                if cadence['change']:
                                    motor_note+=' ｜ 次の環境へ'
                                ack['free_stage']=cadence
                                ack['critique_target']={'id':last_free[0],'step':last_free[1]} if last_free else {}
                            ack['os_rehearsal']={'place':seen['place'],'motor':motor_note}
                        await port.send('ack', ack)
                        step += 1
                        dump(folder/'status.json', {'state':'running','run':token,'verified_results':step,
                             'last_intent':previous['verb'],'last_result':previous['world_status'],
                             'intent_handoff':previous.get('intent_handoff'),'intent_effect':previous.get('intent_effect'),
                             'purpose':command.get('purpose'),'choice_source':command.get('choice_source'),
                             'outcome_evidence':previous['evidence'],
                             'daily_body_expressed':body_expressed,'motor_learning':previous.get('motor_learning')})
                        print(f'{step} | {seen["place"]} | AKARI: {previous["verb"] or "未実行"} | NERVA: {(previous.get("intent_effect") or {}).get("state",previous["world_status"])}'
                              + (f' | {motor_note}' if rehearsal else ''), flush=True)
            status = 'stopped'
        finally:
            stop.set()
            try:await work
            finally:
                ghost.memory.close()
                with Inbox(folder) as box:clear_interrupted(box)
                for audio in (folder/('character-'+token)).glob('speech-*.wav'):
                    audio.unlink(missing_ok=True)
            dump(folder/'status.json', {'state':status,'run':token,'verified_results':step})
            for sig in (signal.SIGINT, signal.SIGTERM):
                loop.remove_signal_handler(sig)
    return step

class _Body:
    def __init__(self, godot, headless, ipc, world, *, rehearsal=False, free_body=False):
        stage_mode='living-open-os-free' if free_body else ('living-open-os-rehearsal' if rehearsal else 'living-open-autonomous')
        self.args = [godot, '--path', str(ROOT), *(['--headless'] if headless else []),
                     'res://nerva/world.tscn', '--', str(ipc),
                     stage_mode+('' if headless else '-visible'),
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
    p.add_argument('--original-room', action='store_true', help='use the private original room in normal mode')
    p.add_argument('--headless', action='store_true')
    p.add_argument('--physics-training', action='store_true', help='AKARI Brain/Ghost with the developmental 3D physics body')
    p.add_argument('--physics-stage',choices=('clear','obstacle'),default='clear')
    p.add_argument('--physics-live',action='store_true',help='show actual local PPO training, not replay')
    p.add_argument('--physics-support-curriculum',action='store_true',help='fade non-propulsive balance assistance; evaluation is unassisted')
    p.add_argument('--step01-natural-corpus',type=Path,help='reviewed human comparisons using the same body features')
    p.add_argument('--physics-steps',type=int,default=8192,help='physics samples per chosen intent')
    p.add_argument('--physics-load-study',action='store_true',help='evaluate a separate excess-load reward experiment')
    p.add_argument('--project',help='same Ghost for text and body; prefix a directed body request with :体 ; audio off')
    p.add_argument('--work-only', action='store_true', help='process approved local file work without a model or character')
    p.add_argument('--cycles', type=int, default=0, help='limit for verification only; normally runs until stopped')
    p.add_argument('--rehearsal', action='store_true', help='varied local Godot conditions in the same AKARI OS')
    p.add_argument('--freeze-motor', action='store_true', help='use the learned controller without updating it in evaluation')
    p.add_argument('--free-body', action='store_true', help='local directional movement practice; no route script')
    p.add_argument("--meet-kim",action="store_true",help="Kimとの初対面を設定。通常起動のみ")
    a = p.parse_args()
    if a.meet_kim and (not a.project or a.rehearsal or a.free_body):p.error("--meet-kim requires a normal --project session")
    if a.free_body and a.freeze_motor:p.error('--freeze-motor applies to the existing gait rig, not free-body practice')
    if a.work_only and a.project: p.error('--project needs the body runtime')
    if a.cycles < 0: p.error('cycles must be nonnegative')
    folder=a.data_dir.expanduser().resolve()
    if a.step01_natural_corpus and (not a.physics_training or not a.physics_live or a.physics_stage!="clear"):
        p.error("Step 0.1 requires the live local physical trainer, with the supported clear-space comparison domain")
    if a.physics_training:
        if a.work_only or a.project or a.original_room or a.rehearsal or a.free_body or a.meet_kim:
            p.error('physics-training accepts the developmental body only, not a room, work, or display mode')
        if not a.cycles:
            p.error('physics-training requires an explicit bounded --cycles')
        if a.physics_steps<2048 or a.physics_steps>524288 or a.physics_steps%2048:
            p.error('physics-steps must be a multiple of 2048 in 2048..524288')
        if a.physics_live and (a.freeze_motor or a.headless):
            p.error('physics-live is actual training; a frozen or headless run cannot be displayed as training')
        if a.physics_support_curriculum and not a.physics_live:
            p.error('balance curriculum requires visible training')
        from nerva.physics_training import run as physical_run
        physical_run(folder,a.cycles,learn=not a.freeze_motor,stage=a.physics_stage,
                     load_study=a.physics_load_study,live=a.physics_live,steps=a.physics_steps,support_curriculum=a.physics_support_curriculum,natural_corpus=a.step01_natural_corpus)
        return
    asyncio.run(work_only(folder) if a.work_only else run(folder,a.godot,a.headless,a.cycles,desk_project=a.project,
        rehearsal=a.rehearsal,free_body=a.free_body,meet_kim=a.meet_kim,original_room=a.original_room,motor_mode="frozen" if a.freeze_motor else "train"))

if __name__ == '__main__':
    main()
