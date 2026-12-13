"""Private desk deliverables and deduplicated observations of their sources."""
import hashlib
import json
import os
from pathlib import Path
import re

DDL = """
CREATE TABLE IF NOT EXISTS desk_artifact(
 id TEXT PRIMARY KEY, project TEXT NOT NULL, root TEXT NOT NULL,
 title TEXT NOT NULL, sources TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS desk_observed(event TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS desk_note(event TEXT PRIMARY KEY,project TEXT NOT NULL,artifact TEXT NOT NULL,text TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS desk_draft_request(project TEXT PRIMARY KEY,request TEXT NOT NULL);
"""


def artifact_path(folder, uid):
    if not re.fullmatch(r"[0-9a-f]{16}", uid):
        raise ValueError("invalid artifact id")
    return folder/"成果物"/f"AKARI-{uid}.txt"


def write_draft(folder, uid, content):
    # This directory is under AKARI's private state, never the source tree.
    path = artifact_path(folder, uid)
    path.parent.mkdir(mode=0o700, exist_ok=True)
    dfd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        fd = os.open(path.name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=dfd)
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as stream:
                stream.write(content)
                stream.flush()
                os.fsync(stream.fileno())
        except BaseException:
            os.unlink(path.name, dir_fd=dfd)
            raise
    finally:
        os.close(dfd)
    return path


def event_key(uid, changes):
    return hashlib.sha256(json.dumps([uid, changes], ensure_ascii=False,
                       sort_keys=True).encode("utf-8")).hexdigest()
