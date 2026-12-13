"""Compare explicitly labelled values. A missing or unclear value is not a match."""
import csv
import html
import io
from pathlib import PurePosixPath
import re

def key(text):
    return " ".join(text.split()).casefold()

def value(text):
    # No guessing about units, aliases, formatting, or meaning.
    return " ".join(text.split())

def find_field(field, text, filename):
    suffix = PurePosixPath(filename).suffix.lower()
    matches=[]
    if suffix in (".csv", ".tsv"):
        reader=csv.reader(io.StringIO(text), delimiter="," if suffix==".csv" else "\t", strict=True)
        while True:
            start=reader.line_num+1
            try:
                row=next(reader)
            except StopIteration:
                break
            except csv.Error as exc:
                raise ValueError(f"表を解釈できない資料: {filename} L{start}") from exc
            if len(row)==2 and key(row[0])==key(field):
                matches.append((start, row[1]))
    else:
        for ln,line in enumerate(text.splitlines(),1):
            m = re.match(r"^\s*(?:[-*+]\s+)?([^:：=]+?)\s*[:：=]\s*(.*?)\s*$", line)
            if m and key(m[1].strip().strip("*"))==key(field):
                matches.append((ln, m[2]))
    # A field appearing more than once isn't disambiguated just to get an answer.
    if len(matches)>8:
        return {"state":"ambiguous","rows":[]}
    if any(len(v)>280 for _,v in matches):
        return {"state":"ambiguous","rows":[]}
    if len(matches)>1:
        return {"state":"ambiguous","rows":matches}
    if not matches or not value(matches[0][1]):
        return {"state":"missing","rows":matches}
    if value(matches[0][1]).casefold() in {
        "未定","不明","未確認","確認中","未記入","未記載","調整中","tbd","tbc","unknown","n/a","-","—","―",
    }:
        return {"state":"missing","rows":matches}
    return {"state":"known","rows":matches}

def clean(text):
    text="".join(ch if ch.isprintable() else " " for ch in text)
    return html.escape(text,quote=False).replace("[","&#91;").replace("!","&#33;")

def render(field, sources):
    groups={}
    unresolved=[]
    for name, result in sources:
        if result["state"]=="known":
            v=value(result["rows"][0][1])
            groups.setdefault(v,[]).append(name)
        else:
            unresolved.append(name)
    if len(groups)>1:
        headline="確認できた資料の記載は不一致です。"
        if unresolved:
            headline+=" 値を特定できない資料もあります。"
    elif unresolved:
        headline="全資料の一致は判定できません。"
    else:
        headline="全資料の記載が一致しています。"
    lines=["# 資料の照合","",f"照合項目: {clean(field)}","",headline,""]
    for name, data in sources:
        status={"known":"確認済み","missing":"値を確認できず","ambiguous":"複数候補または長すぎる記載。値を特定せず"}[data["state"]]
        lines.append(f"## {clean(name)}")
        lines.append(status)
        lines.extend(f"- L{i}: {clean(v) if value(v) else '（記載なし）'}" for i,v in data["rows"])
        lines.append("")
    lines.append("表記だけを照合。どの資料を正とするか、異なる表記が同義かは判断していません。")
    return "\n".join(lines)+"\n"
