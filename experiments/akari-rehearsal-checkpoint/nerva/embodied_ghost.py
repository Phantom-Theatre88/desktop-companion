"""Rehearsal-only choice of how to inspect a perceived subject.
Ghost chooses the semantic action; this layer has no joint positions or motor speeds.
"""
from ghost_goals import GoalGhost
from ghost_core import SemanticEvent, HeartSnapshot
from math import isfinite

class EmbodiedGhost(GoalGhost):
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
        decision = super().pick(observation, at)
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
