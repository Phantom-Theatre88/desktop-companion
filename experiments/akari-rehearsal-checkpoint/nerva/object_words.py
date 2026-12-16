"""Personal visual experience and owner-taught words; never world labels."""
from dataclasses import dataclass
import json
import math
import re

ASK=re.compile(r"(?:何が見え(?:る|た)|見えた特徴(?:を教えて)?|それ(?:は|って)何)[？?。！!]*$")
NAME=r"[ぁ-ゖァ-ヶー一-龯々A-Za-z0-9・ \\-]{1,36}?"
TEACH=re.compile(r"(?:(?:名前は|:teach\\s+)("+NAME+r")(?:だよ|です)?|「("+NAME+r")」(?:だよ|です))[。！!]*$")

def lesson_input(text):
    if re.fullmatch(r"(?:さっき)?教えた名前(?:を覚えてる|は)[？?。！!]*",text):
        return "recall",None
    if ASK.fullmatch(text):return "describe",None
    m=TEACH.fullmatch(text)
    if m:
        name=(m[1] or m[2]).strip()
        if name and re.search(r"[ぁ-ゖァ-ヶ一-龯A-Za-z]",name):
            return "teach",name
    return None


def visible_features(raw):
    if not isinstance(raw,dict) or raw.get("shape") not in {"rectangular","bounded_surface"}:return None
    sizes=raw.get("extent_cm")
    if not isinstance(sizes,list) or len(sizes)!=3 or not all(type(v) is int and 0<=v<=500 for v in sizes) or not any(sizes):
        return None
    color=raw.get("color")
    if color is not None and (not isinstance(color,str) or not re.fullmatch(r"[a-fA-F0-9]{6}",color)):
        return None
    return {"shape":raw["shape"],"extent_cm":sizes[:],"color":color.lower() if color else None}

@dataclass(frozen=True)
class SeenObject:
    room:str
    object_id:str
    features:dict
    at:int

class ObjectWords:
    def __init__(self,db):
        self.db=db
        self.inspected=None
        self.spoken=None
        with db:
            db.execute("""CREATE TABLE IF NOT EXISTS taught_object_word(
                word TEXT, room TEXT, object_id TEXT, features TEXT, at_ms INTEGER,
                PRIMARY KEY (word, room, object_id, features))""")

    def inspect(self,scene,intent,body,at):
        if (intent.get('intent')!='inspect' or body.get('world_status')!='observed'
                or body.get('constraints_ok') is not True
                or any(body.get(k)!=intent.get(k) for k in ('id','object','step'))):
            return
        target=next((x for x in scene['visible'] if x['id']==intent['object'] and x.get('kind')=='item'),None)
        sensed=visible_features(body.get('inspected_optics'))
        if target and sensed and sensed==visible_features(target.get('optics')):
            self.inspected=SeenObject(scene['place'],target['id'],sensed,at)

    @staticmethod
    def still_visible(record,scene,now):
        return (record is not None and record.room==scene['place'] and 0<=now-record.at<=300_000
                and any(x.get('id')==record.object_id and visible_features(x.get('optics'))==record.features
                        for x in scene['visible']))

    def offer(self,scene,now):
        record=self.inspected
        if not self.still_visible(record,scene,now):
            return "今は、見た特徴を確かめられたものがないよ。",None
        shape="四角い形" if record.features["shape"]=="rectangular" else "輪郭が見える物"
        extent=" × ".join(str(v) if v else "1未満" for v in record.features['extent_cm'])
        line=f"{shape}で、見えた範囲は約{extent} cm。"
        if record.features['color']:line+="色は #"+record.features['color']+" に見える。"
        hints=self.candidates(scene)
        match=next((x for x in hints if x['object']==record.object_id),None)
        if match and len(match['words'])==1:
            word=match['words'][0]
            line+=(f"前にKimが「{word}」って教えてくれたものと、見た特徴が合ってる。"
                   if match['match']=='same_observed_object'
                   else f"前に教わった「{word}」に似てるけど、同じものかはまだ分からない。")
        elif match:
            line+="前に教わった名前がいくつかあって、まだ一つには決められない。"
        else:
            line+="名前はまだ分からない。"
        return line,record

    def taught(self,name,scene,now):
        # Teaching is explicit and tied to what Character already displayed.
        record=self.spoken
        if not self.still_visible(record,scene,now):
            return False
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO taught_object_word VALUES (?,?,?,?,?)",
                            (name,record.room,record.object_id,json.dumps(record.features,sort_keys=True),now))
            self.db.execute("""DELETE FROM taught_object_word WHERE rowid IN
                (SELECT rowid FROM taught_object_word ORDER BY at_ms DESC,rowid DESC LIMIT -1 OFFSET 192)""")
        self.spoken=None
        return True

    def recall(self,scene):
        row=self.db.execute("""SELECT word,room,object_id,features FROM taught_object_word
                                  ORDER BY at_ms DESC,rowid DESC LIMIT 1""").fetchone()
        if not row:return "まだ教わった名前はないよ。"
        word,room,ident,raw=row
        candidate=next((c for c in self.candidates(scene) if room==scene["place"] and
                         c["object"]==ident and c["match"]=="same_observed_object"),None)
        if candidate and len(candidate["words"])>1:
            return "ここの物には、前に教わった名前がいくつかある。まだ一つには決められないよ。"
        line=f"前に見たものは、Kimに「{word}」って教わったよ。"
        return line+("今見えている特徴とも合う。" if candidate else "今見ている物と同じかは、まだ分からない。")

    def candidates(self,scene):
        results=[]
        words=self.db.execute("SELECT word,room,object_id,features FROM taught_object_word ORDER BY at_ms DESC,rowid DESC").fetchall()
        for x in scene['visible']:
            features=visible_features(x.get('optics'))
            if not features:continue
            same=set()
            similar=set()
            for word,room,ident,raw in words:
                saved=json.loads(raw)
                if saved["shape"]!=features["shape"]:continue
                if room==scene['place'] and ident==x['id']:
                    if saved==features:same.add(word)
                    continue
                # Unknown color or a conflicting color is not supporting evidence.
                if not saved['color'] or saved['color']!=features['color']:continue
                if math.dist(saved['extent_cm'],features['extent_cm'])<=3.:
                    similar.add(word)
            names=same or similar
            if names:
                results.append({"object":x['id'],"words":sorted(names)[:4],
                    "source":"taught_by_kim","match":"same_observed_object" if same else "similar_observed_features"})
        return results[:8]

