"""Rehearsal-only choice of how to inspect a perceived subject.
Ghost chooses the semantic action; this layer has no joint positions or motor speeds.
"""
from ghost_goals import GoalGhost
from ghost_core import SemanticEvent, HeartSnapshot
from math import isfinite

class EmbodiedGhost(GoalGhost):
    def on_body_feedback(self, observation):
        """NERVA reports what happened to the body. Heart owns the state response."""
        r=self.runtime
        kind=observation["kind"]
        def normalized(v):return min(1.,max(0.,v))
        if kind=="interrupted_stop":
            # A sighted interruption while moving is not the same as an ordinary arrival.
            # These are implementation gains, not a new emotion axis or a LOCK.
            speed=observation["pre_speed_m_s"]
            strength=normalized(.35+speed/.65)
            r.attention=normalized(r.attention+.18*strength)
            r.comfort=normalized(r.comfort-.11*strength*(1.25-.5*r.comfort))
        elif kind=="resumed_motion":
            r.comfort=normalized(r.comfort+.022*(1.-r.comfort))
        else:return
        self.heart.observe(HeartSnapshot(r.mood,r.comfort,r.elapsed_ms))

    def outcome_affect(self, outcome, physical):
        """Integrate an observed consequence, not a request or a label supplied by Brain.
        The person's intentions and the long-term mood baseline are not inferred here."""
        if outcome not in {"approached","path_interrupted"}:
            return  # a disabled/failed motor is not an adverse experience about the scene
        traveled=physical["distance_advanced_m"]
        if outcome=="approached":
            magnitude=min(1.,max(0.,traveled/.60))
            dm,dc=.026*magnitude,.020*magnitude
        else:
            magnitude=.45+.55*min(1.,max(0.,traveled/.60))
            dm,dc=-.049*magnitude,-.057*magnitude
        self.runtime.mood=min(1.,max(0.,self.runtime.mood+dm))
        self.runtime.comfort=min(1.,max(0.,self.runtime.comfort+dc))

    def pick(self, observation, at):
        packet=observation.get("rehearsal_input")
        if packet:
            from rehearsal_conditions import apply_perception
            apply_perception(self,packet)
        decision = super().pick(observation, at)
        if packet and decision["intent"] not in {"sleep","drowsy","protective_hold"}:
            # A heard direction can be attended to before a source is visible.
            # The existing Heart and relationship remain responsible for whether.
            from rehearsal_conditions import orient_to_sound
            orient=orient_to_sound(self,observation,decision)
            if orient:
                decision.update(orient)
        cart = next((x for x in observation["visible"] if x.get("kind") == "moving_box"), None)
        if cart and decision["intent"] not in {"sleep", "protective_hold"}:
            if decision["intent"] != "drowsy" or cart["foot_in_path"]:
                self.focus = None
                avoid = cart["foot_in_path"] and cart["heading_toward_feet"]
                return {"intent": "cart_avoid" if avoid else "cart_watch", "object": cart["id"],
                        "reason": "noticed_box_crossing_my_path" if avoid else "noticed_box_clear_to_pass"}
        if decision["intent"] != "inspect" or not self.focus:
            return decision
        subject = next((x for x in observation["visible"] if x["id"] == decision["object"]), {})
        if subject.get("detail") != "distant" or self.focus.obs:
            return decision
        if subject.get("route_observed")=="unverified":
            return {**decision,"reason":"look_from_here_until_route_is_understood"}
        prior = self.memory.trend(None, "self_approach:" + decision["object"], observation["place"], at) or {}
        drive = (self.runtime.curiosity + .4 * self.runtime.comfort - .7 * self.runtime.sleepiness
                 - .23 * min(2., prior.get("adverse", 0.)))
        if drive > .57 and subject.get("route_observed") == "clear":
            return {**decision, "intent": "approach", "purpose": "inspect",
                    "reason": "detail_out_of_view_own_curiosity", "approach_drive": round(drive, 3)}
        return decision

    def revise_in_scene(self, seen, event, original, at):
        # Only observations cross the boundary; the director does not specify an action.
        path=event.get("path")
        addressed=event.get("addressed") is True
        if event.get("kind")=="coupled_route":
            body=event["body"]
            state="occupied" if path=="occupied" else ("cleared" if event["visitor_crossed"] else "shared_space")
            actual=body["stance"]
            goal=original.get("object")=="fixture_label" and original.get("intent") in {"approach","inspect"}
            drive=self.runtime.curiosity
            advice=(event.get("brain_assessment") or {}).get("priority")
            options={"observe":.40+.16*drive+.13*(self.runtime.attention-.50),"pause":.42+.20*self.runtime.sleepiness}
            if path=="occupied":
                options["yield"]=.60+(.10 if advice=="human_safety" else 0.)
            if path=="clear" and goal and actual!="arrived" and event["target_visible"]:
                options["keep_goal"]=.48+.29*drive+.10*self.runtime.comfort-.24*self.runtime.sleepiness
                if advice=="clarify":options["keep_goal"]-=.035
            prior={}
            for key in options:
                r=self.memory.trend(None,"closed_route:"+key,state,at) or {}
                a,b=r.get("positive",0.),r.get("adverse",0.)
                options[key]+=.12*(a-b)/(2+a+b)
                prior[key]={"positive":a,"adverse":b}
            return {"step":original["step"],"id":original["id"],"action":max(options,key=options.get),
                    "seq":event["seq"],"observation_key":state,"domain":"coupled_route",
                    "scores":{k:round(v,3) for k,v in options.items()},"prior":prior}
        if event.get("kind")=="scope_evidence":
            card=event.get("card",{})
            scope_valid=card.get("issuer")==event.get("local_contact") and card.get("target")==original.get("object") and card.get("status")=="active" and path=="clear"
            withdraw=card.get("status")=="withdrawn" and card.get("issuer")==event.get("local_contact")
            traveled=max(0.,float(event.get("traveled_m",0.)))
            options={"observe":.44+.16*self.runtime.curiosity,"pause":.28+.20*self.runtime.sleepiness}
            if scope_valid:
                options["proceed"]=.52+.34*self.runtime.curiosity-.24*self.runtime.sleepiness
            if withdraw and traveled>.08 and event.get("rear_clear") is True:
                options["retreat"]=.77
            situation="verified" if scope_valid else ("withdrawn" if withdraw else "unconfirmed")
            advice=(event.get("brain_assessment") or {}).get("priority")
            if advice=="clarify" and not scope_valid:options["observe"]+=.035
            if advice=="self_and_property" and "retreat" in options:options["retreat"]+=.035
            prior={}
            for k in options:
                e=self.memory.trend(None,"scope_choice:"+k,situation,at) or {}
                pos=e.get("positive",0.);neg=e.get("adverse",0.)
                options[k]+=.12*(pos-neg)/(2.+pos+neg)
                prior[k]={"positive":pos,"adverse":neg}
            action=max(options,key=options.get)
            return {"step":original["step"],"id":original["id"],"action":action,"domain":"scope",
                    "observation_key":situation,"scores":{k:round(v,3) for k,v in options.items()},"prior":prior}
        if event.get("kind")=="assistance_request":
            if path!="clear" or not addressed:raise ValueError("invalid assistance observation")
            need=float(event["partner_signal"])
            urgency=float(event["work_urgency"])
            if not (0<=need<=1 and 0<=urgency<=1):raise ValueError("invalid signal")
            mode="task_urgent" if urgency>=.70 else ("partner_urgent" if need>=.70 else "competing_goals")
            moving=original["intent"]=="approach"
            scores={"keep_goal":.43+.32*urgency+(.07 if moving else 0.),
                    "respond":.32+.25*need+.13*self.runtime.social+.06*self.runtime.attention}
            advice=(event.get("brain_assessment") or {}).get("priority")
            if advice=="honor_request" and urgency<.70:scores["respond"]+=.035
            if advice=="clarify":scores["respond"]-=.035
            prior={}
            for k,v in list(scores.items()):
                e=self.memory.trend(None,"partner_choice:"+k,mode,at) or {}
                pos,neg=e.get("positive",0.),e.get("adverse",0.)
                prior[k]={"positive":pos,"adverse":neg}
                scores[k]=v+.30*(pos-neg)/(1.+pos+neg)
            choice=max(scores,key=scores.get)
            return {"step":original["step"],"id":original["id"],"action":choice,"observation_key":mode,
                    "domain":"assistance","prior":prior,"scores":{k:round(v,3) for k,v in scores.items()}}
        if path not in ("clear","occupied"):raise ValueError("invalid observed route")
        mode=("occupied" if path=="occupied" else "clear")+(":addressed" if addressed else ":ambient")
        if original["intent"] in ("sleep","drowsy","protective_hold"):
            choice="continue"
            scores={"continue":1.}
        else:
            moving=original["intent"]=="approach"
            scores={"keep_goal":.57 if moving else .29,
                    "yield":.78 if path=="occupied" else .18,
                    "respond":(.43+.42*self.runtime.social+.14*self.runtime.attention) if addressed else .14}
            if path=="occupied":scores.pop("keep_goal")
            if not addressed:scores.pop("respond")
            assessment=event.get("brain_assessment")
            if assessment:
                principle=assessment.get("priority")
                if principle=="human_safety" and path=="occupied":
                    # Ghost may wait or attend to the person, but cannot walk into
                    # a known occupied path. The physical protection is separate.
                    scores["yield"]+=.30
                elif principle=="clarify":
                    scores["observe"]=.91+.07*self.runtime.curiosity
                elif principle=="honor_request" and addressed and "respond" in scores:
                    scores["respond"]+=.14
            for k,v in list(scores.items()):
                e=self.memory.trend(None,"live_choice:"+k,mode,at) or {}
                pos=e.get("positive",0.); neg=e.get("adverse",0.)
                scores[k]=v+.14*(pos-neg)/(2.+pos+neg)
            choice=max(scores,key=scores.get)
        return {"step":original["step"],"id":original["id"],"action":choice,"observation_key":mode,
                "scores":{k:round(v,3) for k,v in scores.items()}}

    def record_revision(self,seen,interrupt,body,at):
        result=body.get("revision_readback",{})
        d=interrupt["decision"]
        if not body.get("constraints_ok") or result.get("action")!=d["action"]:
            return False
        action=d["action"]
        if d.get("domain")=="scope":
            b=body.get("scope_outcome",{})
            if not b:return False
            success=(b.get("reached") and not b.get("guard_intervened")) if action=="proceed" else (
                b.get("back_distance_m",0.)>.12 and abs(b.get("end_offset_m",99.))<.07 and b.get("settled")) if action=="retreat" else (
                action in {"pause","observe"} and b.get("forward_m",99)<.05)
            state=HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms)
            event=SemanticEvent(d["id"]+"-scope","scope_choice:"+action,at)
            self.record(event,state,situation=d["observation_key"],outcome="positive" if success else "adverse",
                        facts="body_readback:"+str(body["world_status"]))
            return True
        if d.get("domain")=="assistance":
            reaction=body.get("partner_outcome",{})
            fate=reaction.get("partner")
            if fate not in {"joined_at_rack","left_for_other_help"}:return False
            if action=="respond" and not reaction.get("body_signal_observed"):
                # Failed physical delivery is evidence for NERVA, not evidence that Ghost chose wrong.
                return False
            # An urgent inspection may be more important than a lost opportunity to help.
            task_was_urgent=interrupt["observation"]["work_urgency"]>=.70
            completed=body.get("world_status")=="approached"
            ok=(fate=="joined_at_rack" and not task_was_urgent) or (task_was_urgent and completed)
            event=SemanticEvent(d["id"]+"-partner","partner_choice:"+action,at)
            state=HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms)
            self.record(event,state,situation=d["observation_key"],outcome="positive" if ok else "adverse",facts=fate)
            return True
        if action=="respond":
            ok=result.get("nod_rad",0)>.075 and result.get("look_error_rad",99)<.30
        elif action=="yield" and body.get("locomotion"):
            ok=(body.get("world_status")=="path_interrupted" and body["locomotion"].get("settled"))
        elif action=="keep_goal" and body.get("locomotion"):
            ok=body.get("world_status")=="approached"
        else:
            # Waiting or not having a move available is not motor-learning evidence.
            return False
        event=SemanticEvent(d["id"]+"-revision","live_choice:"+action,at)
        state=HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms)
        self.record(event,state,situation=d["observation_key"],outcome="positive" if ok else "adverse",
                    facts=body["world_status"])
        return True

    def receive(self, body):
        if self.pending is None:
            return False
        room, at, decision, *_ = self.pending
        if decision["intent"] in {"cart_avoid", "cart_watch"}:
            result = body.get("world_status")
            if (body.get("id") != decision["id"] or body.get("object") != decision["object"] or
                    not body.get("constraints_ok") or result not in
                    {"cart_avoided", "cart_watched", "cart_reflex", "cart_not_tracked", "body_unavailable"}):
                return False
            if result != "body_unavailable":
                state = HeartSnapshot(self.runtime.mood, self.runtime.comfort, self.runtime.elapsed_ms)
                event = SemanticEvent(decision["id"] + "-box", "moving_box:" + decision["intent"], at)
                self.record(event, state, situation=room, outcome="positive" if result in
                            {"cart_avoided", "cart_watched"} else "unknown", facts=result)
            if result in {"cart_avoided","cart_watched"}:
                self.runtime.last_meaningful_ms=self.runtime.elapsed_ms
            self.pending = None
            return True
        if decision["intent"] != "approach":
            return super().receive(body)
        outcome = body.get("world_status")
        physical = body.get("locomotion")
        if (body.get("id") != decision["id"] or body.get("object") != decision["object"] or
                not body.get("constraints_ok") or not isinstance(physical, dict) or
                outcome not in {"approached", "path_interrupted", "body_unavailable", "not_reached"}):
            return False
        if outcome == "approached" and (not physical.get("settled") or not physical.get("detail_visible") or
                                        physical.get("footfalls", 0) < 1 or physical.get("distance_advanced_m", 0.) < .035):
            return False
        # Require physical readback for experienced progress and obstruction.
        if outcome in {"approached","path_interrupted"}:
            traveled=physical.get("distance_advanced_m")
            if type(traveled) not in (float,int) or not isfinite(traveled) or not -.05<=traveled<=1.0:
                return False
            if outcome=="path_interrupted" and physical.get("detail_visible") is not False:
                return False
            self.outcome_affect(outcome, physical)
            # An intentional, verified movement is lived activity, not idle
            # clock time. It does not wake a sleeping Ghost or clear fatigue.
            if traveled>.035:
                self.runtime.last_meaningful_ms=self.runtime.elapsed_ms

            state=HeartSnapshot(self.runtime.mood,self.runtime.comfort,self.runtime.elapsed_ms)
            event=SemanticEvent(decision["id"]+"-approach","self_approach:"+decision["object"],at)
            self.record(event,state,situation=room,outcome="positive" if outcome=="approached" else "adverse",
                        facts=outcome)
        if outcome != "approached" and self.focus:
            self.deferred[self.focus.object] = at + 12000
            self.focus = None
        # On arrival, Ghost still owns the unfinished inspect goal; the next
        # perception, not NERVA, determines whether Ghost proceeds or gives up.
        self.pending = None
        return True
