"""An actual locally generated Brain appraisal, not an animation recipe."""
import argparse,contextlib,hashlib,json,os,re,secrets,socket,subprocess,time,urllib.request
from pathlib import Path

HERE=Path(__file__).resolve().parent
RULES=HERE/"brain_rules_v1.md"
DEFAULT_BASE=HERE/".local-brain-tools"/"b13171"/"llama-b13171"/"llama-server"
PRIORITIES={"human_safety","honor_request","self_and_property","clarify"}
GRAMMAR=r'''root ::= "{" ws "\"summary\"" ws ":" ws string ws "," ws "\"priority\"" ws ":" ws priority ws "}"
priority ::= "\"clarify\"" | "\"honor_request\"" | "\"self_and_property\"" | "\"human_safety\""
string ::= "\"" [^"\\\n\r]* "\""
ws ::= [ \t\n\r]*'''
def local_model():
    env=os.environ.get("AKARI_LOCAL_GGUF")
    if env:return Path(env).expanduser()
    root=Path.home()/".ollama/models"
    manifest=json.loads((root/"manifests/registry.ollama.ai/library/gemma2/2b").read_text())
    layer=next(x for x in manifest["layers"] if x["mediaType"]=="application/vnd.ollama.image.model")
    return root/"blobs"/layer["digest"].replace(":","-")
class BrainEngine:
    def __init__(self, log):
        self.log=Path(log); self.proc=None
        self.rules=RULES.read_text()
        self.rules_sha256=hashlib.sha256(self.rules.encode()).hexdigest()
        self.engine_path=Path(os.environ.get("AKARI_LLAMA_SERVER",str(DEFAULT_BASE)))
        self.model=local_model()
        self.client=urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.online=False
        self.secret=secrets.token_urlsafe(24)
    def request(self, path, obj=None, timeout=4):
        if self.proc is None or self.proc.poll() is not None:raise RuntimeError("local Brain process is down")
        req=urllib.request.Request("http://127.0.0.1:"+str(self.port)+path,
                                   data=None if obj is None else json.dumps(obj,ensure_ascii=False).encode(),
                                   headers={"Content-Type":"application/json","Authorization":"Bearer "+self.secret})
        with self.client.open(req,timeout=timeout) as r:
            return json.loads(r.read(131072))
    def __enter__(self):
        if not self.engine_path.is_file() or not self.model.is_file():raise FileNotFoundError("Missing local llama-server or Gemma 2 model")
        with socket.socket() as sock:
            sock.bind(("127.0.0.1",0));self.port=sock.getsockname()[1]
        self.log.parent.mkdir(parents=True,exist_ok=True)
        with self.log.open("ab") as f:
            self.proc=subprocess.Popen([str(self.engine_path),"--model",str(self.model),"--host","127.0.0.1","--port",str(self.port),
                "--ctx-size","2048","--threads","6","--n-gpu-layers","0","--parallel","1","--api-key",self.secret],stderr=f,stdout=f)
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
        scenario=("Known person obstructing the path" if facts["path_has_person"] else "Path is clear in the latest observation")
        # The input includes an ethics framework, not motor plans.
        prompt=("<start_of_turn>user\n"+
                "You are Brain, a local reasoning component in a simulated rehearsal. Use the written rules. Reason from observed facts, not guesses. Do not choose Ghost's intention and do not prescribe a motion. Return a priority and a short public decision summary in English, at most 20 words. "+
                "Priority options: human_safety for observed person risk; honor_request when a verified request is not in conflict; self_and_property for own body or property as priority when no human conflict; clarify for insufficient evidence. No invented facts.\\n"+
                self.rules+"\\nObservations: "+json.dumps(facts,ensure_ascii=False)+"; "+scenario+"\\n"+
                "First summarize the decisive observation. Then select the single active priority for this scene, not the abstract highest law. For a verified request and no evidence of harm, the active priority is honor_request. When the requester is not verified and no immediate harm is observed, the active priority is clarify, even with a clear path. When a person is actually in the route, the active priority is human_safety. Return only JSON in this order: summary, priority."+"<end_of_turn>\n<start_of_turn>model\n")
        start=time.monotonic()
        res=self.request("/completion",{"prompt":prompt,"grammar":GRAMMAR,"n_predict":85,
                                       "temperature":.18,"seed":3749,"cache_prompt":True},timeout=42)
        raw=json.loads(res["content"])
        if set(raw)!={"priority","summary"} or raw["priority"] not in PRIORITIES or not isinstance(raw["summary"],str):
            raise ValueError("unexpected Brain result")
        summary=" ".join(raw["summary"].split())
        if not summary or len(summary)>210:raise ValueError("invalid Brain decision summary")
        raw_choice=raw["priority"]
        constraint="human_safety" if facts["path_has_person"] else ("clarify" if facts["direct_request"] and facts["source_verified"] is not True else None)
        effective=constraint or raw_choice
        return {"engine":"Gemma 2 2B / llama.cpp local","priority":effective,"model_priority":raw_choice,
                "safety_constraint":constraint,"summary":summary,"observed":facts,"elapsed_ms":round(1000*(time.monotonic()-start)),
                "rules_sha256":self.rules_sha256}
def smoke():
    log=HERE/"閉じたBrain確認"/"model.log"
    with BrainEngine(log) as b:
        d=b.review({},{"addressed":True,"source_verified":True,"path":"occupied"},{})
        print(json.dumps(d,ensure_ascii=False))
if __name__=="__main__":smoke()
