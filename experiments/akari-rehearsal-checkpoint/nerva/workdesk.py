from __future__ import annotations

import argparse
from contextlib import closing, contextmanager
from hashlib import sha256
import json
import html
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
import stat
import time
import uuid

try:
    from .work_compare import find_field, render as render_comparison
except ImportError:
    from work_compare import find_field, render as render_comparison

MAX_SOURCE = 384 * 1024
ALLOWED = {".txt", ".md", ".csv", ".tsv"}

def safe_path(name):
    if not isinstance(name,str) or not name or len(name)>240 or "\\" in name or "\x00" in name:
        raise ValueError("invalid source path")
    p=PurePosixPath(name)
    if p.is_absolute() or any(x in ("..",".") for x in p.parts) or p.suffix.lower() not in ALLOWED:
        raise ValueError("use a relative .txt, .md, .csv or .tsv source path")
    return p

def read_source(root, name):
    p=safe_path(name)
    # Walk relative to the approved directory and never follow links.
    with contextmanager(_walk)(root,p) as fd:
        info=os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or not 0<info.st_size<=MAX_SOURCE:
            raise ValueError("source must be a small regular text file")
        with os.fdopen(os.dup(fd),"rb") as f:
            data=f.read(MAX_SOURCE+1)
    if len(data)>MAX_SOURCE:raise ValueError("source is too large")
    return sha256(data).hexdigest(),data.decode("utf-8-sig")

def _walk(root,p):
    path=Path(root)
    if not path.is_absolute():raise ValueError('approved root must be absolute')
    fds=[os.open(path.anchor,os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)]
    try:
        for part in (*path.parts[1:], *p.parts[:-1]):
            fds.append(os.open(part,os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW,dir_fd=fds[-1]))
        fds.append(os.open(p.name,os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,dir_fd=fds[-1]))
        yield fds[-1]
    finally:
        for fd in reversed(fds):os.close(fd)

def select(query,text):
    q=set(re.findall(r"[a-zA-Z0-9_-]{2,}|[\u3040-\u30ff\u3400-\u9fff]+",query.casefold()))
    # Japanese inputs do not need spaces between words. Bigrams avoid treating
    # an entire Japanese clause as an exact search term.
    grams={x[n:n+2] for x in q if ord(x[0])>127 for n in range(len(x)-1)}
    candidates=[]
    for i,line in enumerate(text.splitlines(),1):
        raw=line.strip()
        if not raw or len(raw)>600:continue
        folded=raw.casefold()
        hits=3*sum(x in folded for x in q)+sum(x in folded for x in grams)
        if hits:candidates.append((-hits,i,raw))
    return [(i,raw) for _,i,raw in sorted(candidates)[:4]]

def report(question, sources):
    lines=["# 資料レビュー", "", "依頼: "+question, "", "指定資料から該当箇所を抜粋し、資料・行番号を添付。",
           "資料にない結論は補っていません。", ""]
    for name, refs in sources:
        lines.append("## "+name.replace("\n"," ").replace("\r"," "))
        lines.extend(f"- L{i}: "+html.escape(line,quote=False).replace("[","&#91;").replace("!","&#33;") for i,line in refs)
        if not refs:lines.append("- 該当箇所を確認できませんでした。")
        lines.append("")
    return "\n".join(lines)+"\n"

class WorkDesk:
    """Local inbox. Brain's work memory is not written to Ghost's experiences."""
    def __init__(self, data_dir):
        self.path=Path(data_dir)/"brain-work.sqlite3"
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.db=sqlite3.connect(self.path,timeout=5)
        self.db.row_factory=sqlite3.Row
        self.db.execute("PRAGMA foreign_keys=ON")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS work_job(
              id TEXT PRIMARY KEY, question TEXT NOT NULL, root TEXT NOT NULL,
              status TEXT NOT NULL, result TEXT, note TEXT, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS comparison_job(
              job TEXT PRIMARY KEY REFERENCES work_job(id));
            CREATE TABLE IF NOT EXISTS work_source(
              job TEXT NOT NULL REFERENCES work_job(id), seq INTEGER NOT NULL, name TEXT NOT NULL,
              hash TEXT, excerpts TEXT, PRIMARY KEY(job,seq));
        """)
    def close(self):self.db.close()
    def submit(self,root,question,names,*,job_id=None, kind="review"):
        path=Path(root).expanduser()
        root=path.resolve(strict=True)
        if job_id and path != root:raise ValueError('approved root has moved')
        question=" ".join(question.split())
        if not root.is_dir() or not question or len(question)>600 or not 1<=len(names)<=12:
            raise ValueError("one question (1 to 600 characters) and 1 to 12 approved text sources required")
        if kind not in ("review","compare") or (kind=="compare" and (len(names)<2 or len(question)>64)):
            raise ValueError("照合には一つの項目名と二つ以上の資料が必要")
        paths=[safe_path(name).as_posix() for name in names]
        if len(set(paths))!=len(paths):raise ValueError("duplicate source")
        uid=job_id or uuid.uuid4().hex[:16]
        with self.db:
            self.db.execute("INSERT INTO work_job VALUES (?,?,?,'queued',NULL,NULL,?)",(uid,question,str(root),time.time()))
            if kind=="compare":self.db.execute("INSERT INTO comparison_job VALUES (?)",(uid,))
            self.db.executemany("INSERT INTO work_source(job,seq,name) VALUES (?,?,?)",
                                [(uid,i,n) for i,n in enumerate(paths)])
        return uid
    def step(self):
        # One durable operation per step. The same source is not searched again
        # on normal resume; before handoff source digests are verified again.
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            job=self.db.execute("SELECT * FROM work_job WHERE status IN ('queued','working') ORDER BY created,id LIMIT 1").fetchone()
            if not job:return None
            uid=job["id"]
            comparing=self.db.execute("SELECT 1 FROM comparison_job WHERE job=?", (uid,)).fetchone() is not None
            files=list(self.db.execute("SELECT * FROM work_source WHERE job=? ORDER BY seq",(uid,)))
            try:
                outstanding=next((f for f in files if not f["hash"]),None)
                if outstanding:
                    digest,contents=read_source(job["root"],outstanding["name"])
                    matches=(find_field(job["question"],contents,outstanding["name"]) if comparing
                             else select(job["question"],contents))
                    self.db.execute("UPDATE work_source SET hash=?,excerpts=? WHERE job=? AND seq=?",
                                    (digest,json.dumps(matches,ensure_ascii=False),uid,outstanding["seq"]))
                    self.db.execute("UPDATE work_job SET status='working',note=NULL WHERE id=?",(uid,))
                    return (uid,"source_verified")
                for f in files:
                    digest,_=read_source(job["root"],f["name"])
                    if digest!=f["hash"]:
                        self.db.execute("UPDATE work_source SET hash=NULL,excerpts=NULL WHERE job=? AND seq=?",(uid,f["seq"]))
                        self.db.execute("UPDATE work_job SET note='資料が変わったため該当資料を再確認' WHERE id=?",(uid,))
                        return (uid,"source_changed")
            except (OSError,UnicodeError,ValueError) as exc:
                self.db.execute("UPDATE work_job SET status='blocked',note=? WHERE id=?",
                                (str(exc)[:280],uid))
                return (uid,"blocked")
            sources=[(f["name"],json.loads(f["excerpts"])) for f in files]
            text_report=render_comparison if comparing else report
            output=text_report(job["question"],sources)
            self.db.execute("UPDATE work_job SET status='done',result=?,note=NULL WHERE id=?",(output,uid))
            return (uid,"done")
    def status(self,uid):
        r=self.db.execute("""SELECT w.id,w.status,w.note,w.result,
            CASE WHEN EXISTS(SELECT 1 FROM comparison_job c WHERE c.job=w.id) THEN 'compare' ELSE 'review' END AS kind,
            COUNT(s.seq) AS sources,COUNT(s.hash) AS checked FROM work_job w
            JOIN work_source s ON w.id=s.job WHERE w.id=? GROUP BY w.id""",(uid,)).fetchone()
        if not r:raise ValueError("unknown job")
        return dict(r)
    def recheck(self,uid):
        with self.db:
            r=self.db.execute("UPDATE work_job SET status='queued',note=NULL WHERE id=? AND status='blocked'",(uid,))
            if r.rowcount!=1:raise ValueError("only a blocked job can be rechecked")

def main():
    p=argparse.ArgumentParser(description="AKARI ローカル・資料レビュー")
    p.add_argument("--data-dir",type=Path,default=Path.home()/".local/share/akari-independent")
    sub=p.add_subparsers(dest="command",required=True)
    q=sub.add_parser("submit");q.add_argument("--root",required=True);q.add_argument("--question",required=True);q.add_argument("sources",nargs="+")
    for command in ("status","result","retry"):sub.add_parser(command).add_argument("job")
    w=sub.add_parser("advance");w.add_argument("--steps",type=int,default=1)
    a=p.parse_args()
    with closing(WorkDesk(a.data_dir.expanduser())) as desk:
        if a.command=="submit":print(desk.submit(a.root,a.question,a.sources))
        elif a.command=="advance":
            if a.steps<1:p.error("positive step count required")
            for _ in range(a.steps):
                if not (r:=desk.step()):break
                print(*r)
        elif a.command=="retry":desk.recheck(a.job)
        else:
            r=desk.status(a.job)
            if a.command=="status":
                r.pop("result");print(json.dumps(r,ensure_ascii=False))
            elif r["status"]=="done":print(r["result"],end="")
            else:p.error("job is not done: "+r["status"])

if __name__=="__main__":main()

