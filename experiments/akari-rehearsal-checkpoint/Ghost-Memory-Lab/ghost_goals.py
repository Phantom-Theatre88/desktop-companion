"""Goal selection in Ghost, independent of Brain, NERVA and unseen WORLD state.
All weights are an experimental policy, not a new LOCK/personality claim.
"""
from dataclasses import asdict, dataclass
import json,math
from ghost_clock import RestartableGhost
from ghost_core import SemanticEvent,HeartSnapshot
from ghost_social_review import SocialReview
from ghost_transfer import Transfer

@dataclass
class Focus:
    object: str
    since_ms: int
    purpose: str="inspect"
    room: str=""
    obs: int=0
    lost: int=0
    not_aligned: int=0

class GoalGhost(RestartableGhost):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.social_review=SocialReview(self)
        self.transfer=Transfer(self.memory.db)
        self.focus=None
        self.last_completed=None
        self.pending=None
        self.last_room=None
        self.greeted={}
        self.deferred={}
        self.uncertainty=set()
        if self.resume_gap is not None and self.resume_gap<60_000:
            record=self.restored_extra.get('focus')
            if record:
                self.focus=Focus(**record)
            self.last_completed=self.restored_extra.get('last_completed')
            self.last_room=self.restored_extra.get('last_room')
            self.greeted=self.restored_extra.get('greeted',{})
            self.deferred=self.restored_extra.get('deferred',{})
    def checkpoint(self,*,at_ms=None):
        # An in-flight body motion is never replayed on startup: store intent
        # only after a verified frame and re-evaluate the next observation.
        if self.pending is not None:raise RuntimeError('finish or explicitly abandon the in-flight body operation before checkpoint')
        return super().checkpoint(at_ms=at_ms,extra={
            'focus':asdict(self.focus) if self.focus else None,
            'last_completed':self.last_completed,'last_room':self.last_room,'greeted':self.greeted,'deferred':self.deferred})
    def _history(self,room,subject,at):
        # Use the one Memory engine: frequent observations become a topic's
        # trend. Do not keep a second table with an unlimited raw event stream.
        t=self.memory.trend(None,'self_goal_outcome:'+subject,room,at)
        return {'observed':t['positive'],'occluded':t['adverse']} if t else {}
    def pick(self,observation,at):
        if self.pending is not None: raise ValueError('wait for outcome of existing intention')
        if observation.get('cue') is not None:
            raise ValueError('the experiment never supplies an action cue')
        tick=SemanticEvent('clock-'+str(at),'elapsed_only',at)
        base=self.choose(tick,observation['place'])
        room=observation['place']
        if self.last_room is not None and self.last_room!=room:
            self.focus=None
            self.last_completed=None
            self.deferred.clear()
            self.uncertainty.clear()
        self.last_room=room
        self.deferred={k:v for k,v in self.deferred.items() if at<v}
        visible={x['id']:x for x in observation['visible'] if x['visibility']=='visible'}
        # Unfamiliar equipment is uncertainty, not an attribution of unsafe intent.
        unknown={k for k,o in visible.items() if o.get('kind')!='person' and o.get('meaning_unknown')}
        if unknown-self.uncertainty:
            self.runtime.comfort=max(0.,self.runtime.comfort-.018)
            self.runtime.curiosity=min(1.,self.runtime.curiosity+.022)
            self.heart.observe(HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms))
        self.uncertainty=unknown
        # An observed fast approach into the protected zone preempts any goal.
        # No training outcome, preference, or Brain message can overrule the hold.
        for k,o in visible.items():
            distance=o.get('distance')
            speed=o.get('observed_approach_m_s')
            if (type(distance) in (int,float) and math.isfinite(distance) and 0<distance<.42
                and type(speed) in (int,float) and math.isfinite(speed) and speed>.35):
                previous=self.focus.object if self.focus else None
                self.focus=None
                return {'intent':'protective_hold','object':'','stopped':previous,
                        'reason':'observed_fast_approach_near_body','observed_source':k}
        # Seeing a known person repeatedly during one visit isn't a series of new greetings.
        visible_ids={o.get('identity') for o in visible.values() if o.get('kind')=='person' and o.get('identity')}
        for key,m in list(self.greeted.items()):
            if key in visible_ids:
                m['last_seen_ms']=at
            elif at-m['last_seen_ms']>12000:
                self.greeted.pop(key)
        action=base['intent']
        if action in ('sleep','drowsy'):
            stop=self.focus.object if self.focus else None
            self.focus=None
            return {'intent':action,'object':'','accepted_from':None,'stopped':stop,
                    'reason':'own_sleepiness'}
        if self.focus and self.focus.object not in visible:
            stop=self.focus.object;self.focus=None
            return {'intent':'wait','object':'','stopped':stop,'reason':'object_no_longer_perceived'}
        if self.focus:
            return {'intent':self.focus.purpose,'object':self.focus.object,'reason':'unfinished_goal'}
        interest={n["target"]:n for n in observation.get("object_notices",())}
        unexpected={k for k,n in interest.items() if n["fresh"] and n["recognition"]=="unexpected_feature"}
        if self.last_completed and len(visible)>1:
            visible={k:v for k,v in visible.items() if k!=self.last_completed or k in unexpected}
        scores={}
        purposes={}
        reasons={}
        for k,o in visible.items():
            if k in self.deferred:continue
            if o.get('kind')=='person':
                actor=o.get('identity')
                if not actor or actor in self.greeted or self.last_completed==k:continue
                social_view=self.social_review.estimate(actor,room,at)
                if social_view=='unresolved':continue
                evidence=self.memory.trend(actor,'social_approach',observation['place'],at)
                if not evidence:continue
                favorable=evidence['positive']-evidence['adverse']
                if favorable<3:
                    # Recognizing a repeated visitor is not proof of their intentions.
                    if evidence['effective_count']<3 or evidence['adverse']>evidence['positive']+.5:continue
                    scores[k]=.45+self.runtime.attention*.13
                else:scores[k]=.42+.24*min(1,evidence['positive']/5)+self.runtime.attention*.16
                scores[k]+=(self.runtime.social-.5)*.22+(self.runtime.comfort-.5)*.12
                purposes[k]='acknowledge'
                reasons[k]='recalled_context_of_person' if social_view=='circumstantial' else 'known_relationship_and_current_attention'
                continue
            purposes[k]='inspect'
            reasons[k]='own_curiosity_and_experience'
            history=self._history(observation['place'],k,at)
            observed=history.get('observed',0);lost=history.get('occluded',0)
            understanding=self.growth.understanding(k,room,at)
            if understanding=='revisable_obstruction':
                lost=0
                reasons[k]='recalled_new_evidence_about_obstruction'
            review_bonus=.14 if understanding=='revisiting_obstruction' else 0.
            caution=(self.runtime.comfort-.5)*.18 if o.get('meaning_unknown') else 0.
            score=(review_bonus+caution+self.runtime.curiosity*.63+self.runtime.boredom*.25
                   +o['brightness']*.19-min(4,observed)*.14-min(2,lost)*.075
                   -o['distance']*.035-self.runtime.sleepiness*.4)
            preference=self.transfer.preference(o.get('visible_form'),room,at)
            if preference:
                reasons[k]='uses_experience_from_other_rooms'
            scores[k]=score+preference+interest.get(k,{}).get('interest_bias',0.)
        if scores:
            k=max(scores,key=lambda x:(scores[x],x))
            if scores[k]>.27:
                self.focus=Focus(k,at,purposes[k],room)
                return {'intent':purposes[k],'object':k,'reason':reasons[k],'scored':scores}
        return {'intent':'wait','object':'','reason':'no_worthwhile_visible_goal','scored':scores}
    def dispatch(self,seen,at,uid):
        d={**self.pick(seen,at),'step':seen['step'],'id':uid,
           'expression_energy':.72+.44*self.heart.snapshot().mood,
           'ghost_affect':{'mood':self.runtime.mood,'usual_mood':self.runtime.recovery_mood,
                            'comfort':self.runtime.comfort,'social':self.runtime.social,'affection':self.runtime.affection}}
        perceived_identifier=next((o.get('identity') for o in seen['visible'] if o['id']==d['object']),None)
        witnessed={o['id']:o['identity'] for o in seen['visible'] if o.get('kind')=='person' and o.get('visibility')=='visible' and o.get('identity')}
        shape=next((o.get('visible_form') for o in seen['visible'] if o['id']==d['object'] and o.get('kind')=='item'),None)
        self.pending=(seen['place'],at,d,perceived_identifier,witnessed,shape)
        return d
    def receive(self,body):
        if self.pending is None:return False
        room,at,d,perceived_identifier,witnessed,shape=self.pending
        if (body.get('id')!=d['id'] or body.get('object')!=d['object'] or not body.get('constraints_ok') or
                body.get('world_status') not in {'idle','observed','acknowledged','occluded','not_aligned'}):
            return False
        if d['object']:
            state=body['world_status']
            prior=self._history(room,d['object'],at)
            e=SemanticEvent(d['id']+'-goal','self_goal_outcome:'+d['object'],at,None)
            result={'observed':'positive','acknowledged':'positive','occluded':'adverse'}.get(state,'unknown')
            starting=self.heart.snapshot()
            # An actual completed/occluded goal can affect transient mood without rewriting an episode
            # or assigning blame to a person. Values are lab policy, not an approved personality scale.
            completed=state=='acknowledged' or (state=='observed' and self.focus and self.focus.obs>=1)
            shift=.018 if completed else (-.022 if state=='occluded' else 0.)
            self.runtime.mood=max(0.,min(1.,self.runtime.mood+shift))
            if completed and state=='observed' and d['object'] in self.uncertainty:
                self.runtime.comfort=min(1.,self.runtime.comfort+.012)
            if state=='acknowledged' and perceived_identifier:
                # A satisfying interaction can reduce immediate need for more, while affection rises.
                self.runtime.social=max(0.,self.runtime.social-.035)
                self.runtime.affection=min(1.,self.runtime.affection+.004)
            after=HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms)
            existing=self.growth.understanding(d['object'],room,at)
            notable=state=='occluded' and (prior.get('occluded',0)<.5 or existing=='revisable_obstruction')
            self.record(e,after,situation=room,outcome=result,important=notable,
                        initial_guess='何かで視界が途切れた。理由はまだ不明。' if notable else None,
                        facts=json.dumps({'subject':d['object'],'observed_result':state}))
            if completed or state=='occluded':
                self.growth.learn_outcome(at,result)
            self.growth.interpret(d['object'],room,at,state,completed)
            if state=='occluded' or completed and state=='observed':
                self.transfer.record(shape,room,at,'occluded' if state=='occluded' else 'completed_observation')
            evidence=body.get('witnessed_movement')
            if isinstance(evidence,dict) and isinstance(evidence.get('actor_key'),str):
                self.social_review.witness(actor=witnessed.get(evidence['actor_key']),room=room,at=at,uid=d['id'],
                    body_status=state,evidence=evidence,after=after)
            if state=='acknowledged' and self.focus:
                if perceived_identifier:self.greeted[perceived_identifier]={'last_seen_ms':at}
                self.last_completed=self.focus.object
                self.focus=None
            if state=='observed' and self.focus:
                self.focus.obs+=1
                # One glimpse is not a full inspection; verified repeated observations close the goal.
                if self.focus.obs>=2:
                    self.last_completed=self.focus.object;self.focus=None
            if state=='occluded' and self.focus:
                self.focus.lost+=1
            if self.focus and state=='not_aligned':
                self.focus.not_aligned+=1
                if self.focus.not_aligned>=3:
                    # Let another observable goal have a turn; this is not blame or lasting memory.
                    self.deferred[self.focus.object]=at+12_000
                    self.focus=None
            elif self.focus:
                self.focus.not_aligned=0
        self.pending=None
        return True
