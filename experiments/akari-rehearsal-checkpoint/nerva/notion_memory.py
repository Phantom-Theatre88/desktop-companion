"""Owner-scoped Notion memory for the local Brain. Never used by Ghost."""
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
import re
import secrets
import subprocess
import sys
from pathlib import Path
from threading import Lock
import urllib.error
import urllib.request
from uuid import UUID

API = "https://api.notion.com/v1/"
VERSION = "2026-12-01"
MAX_BODY = 512 * 1024
HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)\s*$")


class MemoryUnavailable(OSError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def page_id(value):
    if not re.fullmatch(r"[0-9a-fA-F]{32}|[0-9a-fA-F-]{36}", value):
        raise ValueError("NotionページのID（URL末尾の32桁）を指定してください")
    return str(UUID(value))


def page_url(pid):
    return "https://app.notion.com/p/" + pid.replace("-", "")


def notion_token(*, writing=False):
    # Environment configuration remains supported for the existing runtime.
    # A Keychain-only installation uses separate read and append credentials.
    token = (os.environ.get("AKARI_NOTION_WRITE_TOKEN", "") if writing else "").strip()
    token = token or os.environ.get("AKARI_NOTION_TOKEN", "").strip()
    role = "追記用" if writing else "読取用"
    if not token and sys.platform == "darwin":
        service = "net.akari.notion.write" if writing else "net.akari.notion.read"
        # A fresh helper disables UI before calling Security.framework. It
        # cannot grant access or prompt; never fall back to the security CLI.
        try:
            got = subprocess.run([sys.executable, "-I", str(Path(__file__).with_name("notion_keychain.py")), service],
                                 stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                 check=False, text=True, timeout=4)
        except (OSError, UnicodeError, subprocess.TimeoutExpired):
            raise MemoryUnavailable(f"Notion認証（{role}）を確認できません。再入力は不要です。") from None
        if got.returncode == 0:
            token = got.stdout.strip()
        elif got.returncode != 44:
            raise MemoryUnavailable(f"Notion認証（{role}）にはこのアプリの読取許可がありません。再入力は不要です。")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", token):
        raise MemoryUnavailable(f"このMacにAKARI専用のNotion認証（{role}）がありません。")
    return token


class NotionMemory:
    def __init__(self):
        self._auth_lock = Lock()
        self._credentials = {}
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())

    def _credential(self, writing):
        # A Partner owns one transport for its lifetime; both a credential and
        # a denial are scoped to the process, never stored in project memory.
        with self._auth_lock:
            if writing not in self._credentials:
                try:
                    self._credentials[writing] = (notion_token(writing=writing), None)
                except MemoryUnavailable as exc:
                    self._credentials[writing] = (None, str(exc))
            token, error = self._credentials[writing]
        if error:
            raise MemoryUnavailable(error)
        return token

    def request(self, path, payload=None):
        token = self._credential(payload is not None)
        target = API + path
        req = urllib.request.Request(target,
            method="GET" if payload is None else "PATCH",
            data=None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            headers={"Authorization": "Bearer " + token, "Notion-Version": VERSION,
                     "Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=8) as response:
                data = response.read(MAX_BODY + 1)
        except urllib.error.HTTPError as exc:
            raise MemoryUnavailable(f"Notionにアクセスできません（HTTP {exc.code}）。") from None
        except (OSError, ValueError):
            raise MemoryUnavailable("Notionに接続できません。") from None
        try:
            parsed = json.loads(data) if len(data) <= MAX_BODY else None
        except (UnicodeError, ValueError):
            parsed = None
        if not isinstance(parsed, dict):
            raise MemoryUnavailable("Notionの応答を完全に読み取れません。")
        return parsed

    def markdown(self, pid):
        pid = page_id(pid)
        result = self.request(f"pages/{pid}/markdown")
        if (result.get("object") != "page_markdown" or result.get("id") != pid
                or result.get("truncated") is not False or result.get("unknown_block_ids")
                or not isinstance(result.get("markdown"), str)):
            raise MemoryUnavailable("Notionページを完全に読み取れません。")
        return result["markdown"]

    def read(self, binding):
        lock_id, heading, note_id = binding
        lock = extract_section(self.markdown(lock_id), heading)
        notes = latest_notes(self.markdown(note_id))
        return {"lock": {"url": page_url(lock_id), "heading": heading,
                         "excerpt": lock, "version": fingerprint(lock)},
                "work_notes": {"url": page_url(note_id), "recent": notes,
                               "version": fingerprint(notes)}}

    def remember(self, binding, text):
        lock_id, _, note_id = binding
        if page_id(lock_id) == page_id(note_id):
            raise ValueError("聖典と仕事の記録は別ページにしてください")
        if not 1 <= len(text) <= 320 or not text.isprintable():
            raise ValueError("保存する要点だけを1〜320文字で入力してください")
        pid = page_id(note_id)
        note = f"AKARIメモ {datetime.now(timezone.utc).isoformat(timespec='seconds')} [{secrets.token_hex(6)}] {text}"
        payload = {"children": [{"type": "paragraph", "paragraph": {
            "rich_text": [{"type": "text", "text": {"content": note}}]}}]}
        result = self.request(f"blocks/{pid}/children", payload)
        rows = result.get("results")
        if (not isinstance(rows, list) or not rows or
                not isinstance(rows[0], dict) or rows[0].get("type") != "paragraph"):
            raise MemoryUnavailable("Notionへの保存を確認できません。再送前にページを確認してください。")
        saved = rows[0].get("paragraph", {}).get("rich_text", [])
        if "".join(p.get("plain_text", "") for p in saved) != note:
            raise MemoryUnavailable("Notionへの保存を確認できません。再送前にページを確認してください。")
        try:
            block_id = page_id(rows[0].get("id", ""))
            verified = self.request(f"blocks/{block_id}")
            parent = verified.get("parent") or {}
            parts = (verified.get("paragraph") or {}).get("rich_text") or []
            verified_note = "".join(p.get("plain_text", "") for p in parts)
            if (verified.get("id") != block_id or verified.get("type") != "paragraph"
                    or parent.get("type") != "page_id" or parent.get("page_id") != pid
                    or verified_note != note):
                raise ValueError("readback mismatch")
        except (MemoryUnavailable, ValueError, TypeError, AttributeError):
            raise MemoryUnavailable("Notionに追記しましたが再読取を確認できません。再送せずページを確認してください。") from None
        return page_url(pid)


RESUME_DRAFT_PREFIX = "再開（下書き・未採用）："
_SAVED_NOTE = re.compile(r"^AKARIメモ [0-9T:+Z-]+ \[[0-9a-f]{12}\] ")


def draft_handoff(text):
    value=text.strip()
    if not 1<=len(value)<=280 or not value.isprintable():
        raise ValueError("次の下書き作業を1〜280文字で指定してください")
    return RESUME_DRAFT_PREFIX+value


def latest_entry(work_notes):
    return re.split(r"\n[ \t]*\n",work_notes.strip())[-1].strip()


def latest_draft_handoff(work_notes):
    # Only the newest paragraph and the explicit draft marker can define a
    # continuation. Narrative notes never turn into commands.
    latest=_SAVED_NOTE.sub("",latest_entry(work_notes),count=1)
    if not latest.startswith(RESUME_DRAFT_PREFIX):
        return None
    task=latest[len(RESUME_DRAFT_PREFIX):].strip()
    return task if 1<=len(task)<=280 and task.isprintable() else None


def fingerprint(value):
    return sha256(value.encode("utf-8")).hexdigest()[:12]


def extract_section(markdown, heading):
    lines = markdown.splitlines()
    headers = [(i, m) for i, line in enumerate(lines) if (m := HEADING.fullmatch(line))]
    matches = [(i, m) for i, m in headers if m[2] == heading]
    if len(matches) != 1:
        raise MemoryUnavailable("登録した聖典・LOCKの見出しが見つからないか、複数あります。")
    start, title = matches[0]
    end = next((i for i, m in headers if i > start and len(m[1]) <= len(title[1])), len(lines))
    text = "\n".join(lines[start+1:end]).strip()
    if not text or len(text) > 850:
        raise MemoryUnavailable("登録した聖典・LOCKの節は空でなく850文字以内にしてください。")
    return text


def latest_notes(markdown):
    # Keep complete newest paragraphs. Never present an older note as the latest
    # after silently dropping an oversized newer entry.
    blocks = [part.strip() for part in re.split(r"\n[ \t]*\n", markdown.strip()) if part.strip()]
    selected = []
    remaining = 740
    for block in reversed(blocks[-3:]):
        separator = 2 if selected else 0
        if len(block) + separator > remaining:
            if not selected:
                raise MemoryUnavailable("最新の仕事メモが長すぎます。要点を740文字以内の段落に分けてください。")
            break
        selected.append(block)
        remaining -= len(block) + separator
    return "\n\n".join(reversed(selected))
