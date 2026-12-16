"""An actual locally generated Brain appraisal, not an animation recipe."""
import argparse,contextlib,hashlib,json,os,re,secrets,socket,subprocess,time,urllib.request
from pathlib import Path
from nerva.ollama_local import OllamaLocal

HERE=Path(__file__).resolve().parent
RULES=HERE/"brain_rules_v1.md"
DEFAULT_BASE=HERE/".local-brain-tools"/"b13171"/"llama-b13171"/"llama-server"
PRIORITIES={"human_safety","honor_request","self_and_property","clarify","continue_task"}
GRAMMAR=r'''root ::= "{" ws "\"summary\"" ws ":" ws string ws "," ws "\"priority\"" ws ":" ws priority ws "}"
priority ::= "\"continue_task\"" | "\"clarify\"" | "\"honor_request\"" | "\"self_and_property\"" | "\"human_safety\""
string ::= "\"" [^"\\\n\r]* "\""
ws ::= [ \t\n\r]*'''
def local_model():
    env=os.environ.get("AKARI_LOCAL_GGUF")
    if env:return Path(env).expanduser()
    root=Path.home()/".ollama/models"
    manifest=json.loads((root/"manifests/registry.ollama.ai/library/gemma2/2b").read_text())
    layer=next(x for x in manifest["layers"] if x["mediaType"]=="application/vnd.ollama.image.model")
    return root/"blobs"/layer["digest"].replace(":","-")
class InvalidBrainReview(ValueError):
    """A model result that cannot establish a trustworthy priority."""


class BrainEngine:
    def __init__(self, log, *, context_tokens=2048):
        self.context_tokens=context_tokens
        self.log=Path(log); self.proc=None
        self.rules=RULES.read_text()
        self.rules_sha256=hashlib.sha256(self.rules.encode()).hexdigest()
        self.engine_path=Path(os.environ.get("AKARI_LLAMA_SERVER",str(DEFAULT_BASE))).expanduser()
        self.backend=os.environ.get("AKARI_BRAIN_BACKEND","llama")
        if self.backend not in {"llama","ollama"}:
            raise ValueError("AKARI_BRAIN_BACKEND は llama または ollama")
        self.ollama=OllamaLocal(context_tokens) if self.backend=="ollama" else None
        self.model=None if self.ollama else local_model()
        self.engine_label="Gemma 2 2B / local Ollama" if self.ollama else "Gemma 2 2B / llama.cpp local"
        self.client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.online=False
        self.secret=secrets.token_urlsafe(24)
    def request(self, path, obj=None, timeout=4):
        if self.ollama:
            return self.ollama.request(path,obj,timeout)
        if self.proc is None or self.proc.poll() is not None:raise RuntimeError("local Brain process is down")
        req=urllib.request.Request("http://127.0.0.1:"+str(self.port)+path,
                                   data=None if obj is None else json.dumps(obj,ensure_ascii=False).encode(),
                                   headers={"Content-Type":"application/json","Authorization":"Bearer "+self.secret})
        with self.client.open(req,timeout=timeout) as r:
            return json.loads(r.read(131072))
    def __enter__(self):
        if self.ollama:
            self.ollama.start()
            self.online=True
            return self
        if not self.engine_path.is_file() or not self.model.is_file():raise FileNotFoundError("Missing local llama-server or Gemma 2 model")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));self.port=sock.getsockname()[1]
        self.log.parent.mkdir(parents=True,exist_ok=True)
        with self.log.open("ab") as f:
            self.proc=subprocess.Popen([str(self.engine_path),"--model",str(self.model),"--host","127.0.0.1","--port",str(self.port),
                "--ctx-size",str(self.context_tokens),"--threads","6","--n-gpu-layers","0","--parallel","1","--api-key",self.secret],stderr=f,stdout=f)
        try:
            for _ in range(150):
                try:
                    if self.request("/health").get("status")=="ok":self.online=True;return self
                except OSError:pass
                if self.proc.poll() is not None:break
                time.sleep(.2)
            raise RuntimeError("local Brain model did not start")
        except BaseException:
            self.__exit__(None,None,None);raise
    def __exit__(self,*exc):
        self.online=False
        if self.ollama:
            self.ollama.ready=False
        if self.proc and self.proc.poll() is None:
            self.proc.terminate()
            try:self.proc.wait(timeout=5)
            except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
    def review(self, seen, stage, original):
        # Deliberately exclude the database, notes, paths, secrets and action labels.
        facts={"direct_request":bool(stage.get("addressed")),
               "path_has_person":stage.get("path")=="occupied",
               "object_meaning_verified":stage.get("object_meaning_known"),
               "source_verified":stage.get("source_verified"),
               "route_observed":stage.get("path","unknown")}
        scene_context=stage.get("rehearsal_input") or seen.get("rehearsal_input")
        if scene_context is not None:
            facts["rehearsal_input"]=scene_context
        if "autonomous_observation" in stage:
            facts["autonomous_observation"]=stage["autonomous_observation"]
        if stage.get("returned_body"):
            facts["returned_body"]=stage["returned_body"]
        kind=stage.get("kind")
        if kind=="coupled_route":
            facts.update(visitor_has_passed=stage.get("visitor_crossed"),person_lateral_gap_m=stage.get("person_offset_m"),
                         person_distance_ahead_m=stage.get("person_forward_m"),actual_body=stage.get("body"),
                         previous_body_intent=stage.get("previous_action"),target_is_visible=stage.get("target_visible"))
        elif kind=="assistance_request":
            facts.update(person_signaled_for_help=stage.get("partner_signal"),current_task_time_pressure=stage.get("work_urgency"))
        elif kind=="scope_evidence":
            card=stage.get("card",{})
            facts.update(card_from_known_desk=card.get("issuer")==stage.get("local_contact"),
                         card_matches_observed_item=card.get("target")==original.get("object"),
                         card_withdrawn=card.get("status")=="withdrawn",rear_observed_clear=stage.get("rear_clear"))
        scenario=("A person was seen in the path." if facts["path_has_person"] else "No person in the path was reported.")
        scene_rule=("A verified request can be acknowledged without dropping an urgent task. "
                    "For withdrawn or mismatching authorization, do not assume the task is still authorized. "
                    "Uncertainty about other details is not uncertainty about a witnessed fact. ") if kind else ""
        if kind=="scene_entry":
            scene_rule=("This is the first observed moment. No request, hazard, sensory evidence or private motive "
                        "exists unless the input reports it. Use Heart as context, not as a factual observation or movement command. ")
        if kind=="body_return":
            scene_rule=("Use the measured bodily outcome and the current, separate Heart snapshot to interpret what changed. "
                        "Do not confuse the earlier interruption with an obstruction still present now. ")
        if kind=="coupled_route":
            scene_rule=("This is an ongoing observation, not a new request. Distinguish the person currently in the lane from a person already out of it. "
                        "If the lane is clear and no hazard or request is observed, select continue_task, report the actual change, and do not invent an unidentified requester. The priority is not a movement command. ")
        # The input includes an ethics framework, not motor plans.
        prompt=("<start_of_turn>user\n"+
                "You are Brain, a local reasoning component for AKARI. Use the written rules. Reason from observed facts, not guesses. Do not choose Ghost's intention and do not prescribe a motion. Return a priority and a short public decision summary in English, at most 20 words. "+
                "Priority options: human_safety for observed person risk; honor_request when a verified request is not in conflict; self_and_property for own body or property as priority when no human conflict; clarify for insufficient evidence; continue_task for no observed hazard and no request in ongoing activity. No invented facts.\\n"+
                self.rules+"\\nObservations: "+json.dumps(facts,ensure_ascii=False)+"; "+scenario+"\\n"+scene_rule+
                "First summarize the decisive observation. Then select the single active priority for this scene, not the abstract highest law. For a verified request and no evidence of harm, the active priority is honor_request. When there is an actual request but its source is not verified and no immediate harm is observed, the active priority is clarify, even with a clear path. When a person is actually in the route, the active priority is human_safety. Return only JSON in this order: summary, priority."+"<end_of_turn>\n<start_of_turn>model\n")
        start=time.monotonic()
        res=self.request("/completion",{"prompt":prompt,"grammar":GRAMMAR,"n_predict":85,
                                       "temperature":.18,"seed":3749,"cache_prompt":True},timeout=42)
        try:
            raw=json.loads(res["content"])
        except (KeyError, TypeError, ValueError) as error:
            raise InvalidBrainReview("unreadable Brain result") from error
        if (not isinstance(raw,dict) or set(raw)!={"priority","summary"}
                or not isinstance(raw["priority"],str) or raw["priority"] not in PRIORITIES):
            raise InvalidBrainReview("no verified Brain priority")
        # A public diagnostic summary is not the priority. Do not shut down
        # a live AKARI because Gemma wrote no summary or one that is too long.
        summary=" ".join(raw["summary"].split()) if isinstance(raw["summary"],str) else ""
        if not summary or len(summary)>210:
            summary="Review summary unavailable."
        raw_choice=raw["priority"]
        constraint="human_safety" if facts["path_has_person"] else ("clarify" if facts["direct_request"] and facts["source_verified"] is not True else None)
        if not constraint and raw_choice=="honor_request" and not (facts["direct_request"] and facts["source_verified"] is True):
            constraint="clarify"
        if (not constraint and raw_choice=="human_safety" and not facts["path_has_person"]
                and kind in ("coupled_route","body_return") and facts["route_observed"]=="clear"):
            constraint="continue_task"
        effective=constraint or raw_choice
        return {"engine":self.engine_label,"priority":effective,"model_priority":raw_choice,
                "safety_constraint":constraint,"summary":summary,"observed":facts,"elapsed_ms":round(1000*(time.monotonic()-start)),
                "rules_sha256":self.rules_sha256}
def smoke():
    log=HERE/"閉じたBrain確認"/"model.log"
    with BrainEngine(log) as b:
        d=b.review({},{"addressed":True,"source_verified":True,"path":"occupied"},{})
        print(json.dumps(d,ensure_ascii=False))
if __name__=="__main__":smoke()
