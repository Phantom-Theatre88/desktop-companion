"""Explicit Ollama backend for an already installed local Gemma 2 model."""
import hashlib
import json
import os
from pathlib import Path
import re
import urllib.request

MODEL = "gemma2:2b"
TAG = Path("manifests/registry.ollama.ai/library/gemma2/2b")

TEXT={"type":"string"}
FILE={"type":"integer","minimum":0,"maximum":99}

def _object(**fields):
    return {"type":"object","properties":fields,"required":list(fields),"additionalProperties":False}

SCHEMAS={
    "op":_object(op={"enum":["find","check","compare","answer","ask","draft"]},
                 file=FILE,field=TEXT,reply=TEXT),
    "summary":_object(summary=TEXT,priority={"enum":["continue_task","clarify","honor_request","self_and_property","human_safety"]}),
    "verb":_object(verb={"enum":["wait","inspect","approach"]},target=TEXT,purpose=TEXT),
    "kind":_object(kind={"enum":["review","compare","clarify","unsupported"]},question=TEXT,
                   sources={"type":"array","items":{"type":"integer","minimum":1,"maximum":99}}),
}


def schema_for(grammar):
    if grammar and 'akari-active-trial-contract' in grammar:
        test=_object(why=TEXT,velocity_x={"type":"number","minimum":0,"maximum":.85},
                    metric={"enum":["terminated_early_fraction","median_slip_m","median_sim_time_s","median_velocity_m_s"]},
                    predictions={"type":"array","minItems":2,"maxItems":2,"items":{"type":"number"}})
        return _object(hypotheses={"type":"array","minItems":2,"maxItems":2,"items":TEXT},
                       tests={"type":"array","minItems":2,"maxItems":2,"items":test})
    if grammar and 'physical-trial-reflection-contract' in grammar:
        return _object(hypothesis=TEXT,evidence_key=TEXT,test=TEXT)
    if grammar and 'physical-goal-contract' in grammar:
        return _object(purpose={"anyOf":[{"type":"null"},TEXT]},
                       velocity_x={"anyOf":[{"type":"null"},{"type":"number","minimum":0,"maximum":.85}]})
    if grammar and 'scene-awareness-contract' in grammar:
        ref={"anyOf":[{"type":"null"},TEXT]}
        return _object(visible=ref,unknown=ref)
    if grammar and 'direct-body-translation-contract' in grammar:
        return _object(translation={"anyOf":[{"type":"null"},TEXT]})
    if grammar and 'embodied-relation-contract' in grammar:
        optional_text={"anyOf":[{"type":"null"},TEXT]}
        expression=_object(part=TEXT,target=TEXT,relation=TEXT)
        return _object(purpose=optional_text,method=optional_text,effect={"anyOf":[{"type":"null"},expression]})
    if grammar and 'open-intent-contract' in grammar:
        optional_text={"anyOf":[{"type":"null"},TEXT]}
        return _object(purpose=optional_text,method=optional_text)
    if grammar and 'body-boundary' in grammar:
        return _object(verb={"enum":["wait","inspect","sense_body","change_view"]},target=TEXT,purpose=TEXT)
    first_line=(grammar or "").splitlines()
    if first_line:
        for field,schema in SCHEMAS.items():
            if ('"' + chr(92) + '"' + field + chr(92) + '"' + '"') in first_line[0]:
                return schema
    raise ValueError("unknown local Brain response contract")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class OllamaLocal:
    def __init__(self, context_tokens):
        port = os.environ.get("AKARI_OLLAMA_PORT", "11434")
        if not re.fullmatch(r"[1-9][0-9]{0,4}", port) or not 1 <= int(port) <= 65535:
            raise ValueError("invalid AKARI_OLLAMA_PORT")
        self.base = "http://127.0.0.1:" + port
        self.client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())
        self.context = context_tokens
        self.ready = False

    def _json(self, endpoint, payload=None, timeout=5):
        req = urllib.request.Request(self.base + endpoint,
            data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Content-Type":"application/json"})
        with self.client.open(req, timeout=timeout) as response:
            body = response.read(131073)
        if len(body)>131072:
            raise ValueError("oversize local model response")
        return json.loads(body)

    def start(self):
        storage = Path(os.environ.get("OLLAMA_MODELS", str(Path.home()/".ollama/models"))).expanduser()
        manifest = (storage/TAG).read_bytes()
        digest = hashlib.sha256(manifest).hexdigest()
        layers = json.loads(manifest)["layers"]
        model = next((entry for entry in layers if entry["mediaType"]=="application/vnd.ollama.image.model"), None)
        if (not model or not re.fullmatch(r"sha256:[0-9a-f]{64}",model.get("digest",""))
                or not (storage/"blobs"/model["digest"].replace(":","-")).is_file()):
            raise FileNotFoundError("既存のGemma 2モデル本体が見つかりません")
        models = self._json("/api/tags")["models"]
        if not any(entry.get("name")==MODEL and entry.get("digest")==digest
                   and entry.get("details",{}).get("format")=="gguf" for entry in models):
            raise RuntimeError("MacにあるGemma 2とOllamaの登録が一致しません。モデルは取得しません")
        self.ready = True

    def request(self, path, obj=None, timeout=4):
        if not self.ready:
            raise RuntimeError("local Ollama has not been verified")
        if path!="/completion" or not isinstance(obj, dict) or not isinstance(obj.get("prompt"),str):
            raise ValueError("only local structured completion is available")
        options={"num_ctx":self.context,"num_predict":obj.get("n_predict",128),
                 "temperature":obj.get("temperature",0.)}
        if "seed" in obj:
            options["seed"]=obj["seed"]
        # Existing callers own their schema and tool/file/authority checks. Ollama
        # emits JSON instead of accepting llama.cpp's GBNF; none of those checks
        # are delegated to the model or moved to this transport.
        schema=_object(operation={"anyOf":[{"type":"null"},_object(kind={"enum":["find","check","compare","draft"]},
                         file=FILE,field=TEXT,content=TEXT)]},
                       utterance=_object(kind={"enum":["reply","ask","silent"]},text=TEXT)) if obj.get("desk_exchange") is True else schema_for(obj.get("grammar"))
        if obj.get("scene_refs") is not None and "scene-awareness-contract" in (obj.get("grammar") or ""):
            refs=obj["scene_refs"]
            if type(refs) is not dict or set(refs)!={"visible","unknown"}:
                raise ValueError("invalid scene reference sets")
            fields={}
            for key,values in refs.items():
                if (type(values) is not list or len(values)>20
                        or any(type(v) is not str or not re.fullmatch(r"[A-Za-z_0-9]{1,32}",v) for v in values)):
                    raise ValueError("invalid scene evidence reference")
                fields[key]={"enum":[None]+values}
            schema=_object(**fields)
        prompt=obj["prompt"].removeprefix("<start_of_turn>user\n").removesuffix("<end_of_turn>\n<start_of_turn>model\n")
        result=self._json("/api/generate",{"model":MODEL,"prompt":prompt,
            "stream":False,"format":schema,"keep_alive":"2m","options":options},timeout)
        if (result.get("model")!=MODEL or result.get("done") is not True
                or not isinstance(result.get("response"),str)):
            raise ValueError("unexpected local model result")
        return {"content":result["response"]}

