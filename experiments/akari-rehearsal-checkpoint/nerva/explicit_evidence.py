"""Expose explicitly requested and already approved short sources as evidence."""
import re

from nerva.workdesk import read_source

NEGATED=re.compile(r"(?:読|確認|照合|調査|検証|参照|検索)[^。！!？?\n]{0,9}(?:ないで|せず|不要|禁止|しない|はいけない|なしで|ずに)|\b(?:don't|do not|without|never)\b",re.I)


def named_snapshot(root, allowed, named, request, *, drafting, requested_check):
    if not named or len(named)>3 or not (drafting or requested_check) or NEGATED.search(request):
        return []
    candidates=re.findall(r"[A-Za-z0-9_.-]+\.(?:txt|md|csv|tsv)(?![A-Za-z0-9_.-])",request,re.I)
    if any(not any(x.casefold()==name.casefold() or name.casefold().endswith("/"+x.casefold())
                   for name in named) for x in candidates):
        return []
    used=0
    snapshots=[]
    for name in allowed:
        if name not in named:
            continue
        try:
            version,body=read_source(root,name)
        except (OSError,ValueError,UnicodeError):
            return []
        used+=len(body)
        rows=[(n,line) for n,line in enumerate(body.splitlines(),1) if line.strip()]
        # Larger sources retain the existing search/precise-read workflow.
        if used>1100 or not rows or len(rows)>14 or any(len(line)>180 for _,line in rows):
            return []
        snapshots.append(({"op":"explicit_snapshot","file":name,"field":"指定資料の本文",
                           "state":"found","rows":rows},version))
    return snapshots
