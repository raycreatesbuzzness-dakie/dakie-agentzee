"""Persistent state, the live event bus and the activity feed for Dakie Agent-zee.

Everything is plain JSON under ~/DakieClips/agentzee so the owner (and Kodah) can read it.
"""
from __future__ import annotations

import json
import os
import queue
import threading
import time
import uuid
from datetime import datetime, timezone, timedelta
from pathlib import Path

HOME = Path.home()
DAKIE = HOME / "DakieClips"
PROJECTS = DAKIE / "projects"
DATA = DAKIE / "agentzee"
SKILL = (HOME / ".claude" / "skills" / "dakie-clips").resolve()   # real folder (~/Dakie/dakie-clips), not the ~/.claude link
APP = Path(__file__).resolve().parent.parent          # .../agentzee
CHARS = DAKIE / "Ai Agents"
PH = timezone(timedelta(hours=8))                      # Philippine time, no DST

for d in ("jobs", "logs", "reports", "kodah", "brain/uploads", "brain/knowledge", "agents"):
    (DATA / d).mkdir(parents=True, exist_ok=True)

_lock = threading.RLock()


def now() -> float:
    return time.time()


def ph_now() -> datetime:
    return datetime.now(PH)


def ph_day(ts: float | None = None) -> str:
    return datetime.fromtimestamp(ts or time.time(), PH).strftime("%Y-%m-%d")


def new_id(n: int = 8) -> str:
    return uuid.uuid4().hex[:n]


def read_json(path: Path, default=None):
    try:
        return json.loads(Path(path).read_text())
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def write_json(path: Path, data, private: bool = False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False))
    if private:
        os.chmod(tmp, 0o600)
    tmp.replace(path)


# ---------------------------------------------------------------- event bus (SSE)
class Bus:
    def __init__(self):
        self.subs: list[queue.Queue] = []
        self.lock = threading.Lock()

    def subscribe(self) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=500)
        with self.lock:
            self.subs.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.subs:
                self.subs.remove(q)

    def emit(self, kind: str, data):
        msg = {"type": kind, "data": data, "t": now()}
        with self.lock:
            for q in list(self.subs):
                try:
                    q.put_nowait(msg)
                except queue.Full:
                    pass


bus = Bus()


# ---------------------------------------------------------------- settings
DEFAULT_SETTINGS = {
    "autopilot": False,                # owner switches it on in Settings (daily research + queue)
    "auto_start_jobs": True,           # approved links start processing one at a time
    "research_time": "08:00",          # PH time
    "report_time": "21:00",
    "cleanup_time": "23:00",
    "weekly_day": 6,                   # 0=Mon .. 6=Sun
    "links_per_day": 2,                # streams Lukie finds a day (owner: 2, set 2026-11-30)
    "clips_per_stream": 10,
    "min_views": 5_000_000,
    "max_views": 20_000_000,
    "min_duration_min": 60,
    "max_duration_min": 360,           # skip longer streams (transcripts get too long for Edith); 0 = no limit
    "english_only": True,
    "limit_auto_resume": True,         # after a usage limit stops the workflow, continue by itself when it resets              # Lukie only picks English-language streams (captions are English only)
    "allow_yellow_rights": True,
    "max_revisions": 2,
    "weekly_insights": True,           # Lukie studies viral Shorts weekly (small Claude cost)
    "approvals": {                     # who decides each gate: "dakie" (AI), "owner" (you), or
        "research_plan": "dakie",      # "timed" (you first; Dakie takes over after takeover_min)
        "top10": "timed",
        "final_clips": "dakie",
        "publish_meta": "dakie",
        "publish_run": "owner",
        "cleanup": "dakie",
    },
    "takeover_min": 5,                 # "timed" gates: minutes you get before Dakie decides
    "models": {"dakie": "sonnet", "lukie": "sonnet", "edith": "sonnet", "poseo": "sonnet",
               "kodah": "sonnet", "jannet": "haiku"},
    # token saver: Opus only where judgment pays off. Edith's top 20 pick reads the whole stream;
    # everything else (edit plans, SEO, reviews, everyday Kodah fixes) runs on the agent's model above.
    "stage_models": {"top20": "opus"},
    "kodah_big_model": "opus",         # Kodah uses this when you tick "Big change (Opus)" in the chat
    "claude_bin": "",                  # auto-detect when empty
    "notify": {"mac": True, "telegram": False, "whatsapp": False},
    "kodah_permission": "acceptEdits",
}


def settings() -> dict:
    with _lock:
        s = read_json(DATA / "settings.json", {}) or {}
        merged = json.loads(json.dumps(DEFAULT_SETTINGS))
        for k, v in s.items():
            if isinstance(v, dict) and isinstance(merged.get(k), dict):
                merged[k].update(v)
            else:
                merged[k] = v
        return merged


def save_settings(patch: dict) -> dict:
    with _lock:
        cur = read_json(DATA / "settings.json", {}) or {}
        for k, v in patch.items():
            if k not in DEFAULT_SETTINGS:
                continue
            if isinstance(v, dict) and isinstance(cur.get(k), dict):
                cur[k].update(v)
            else:
                cur[k] = v
        write_json(DATA / "settings.json", cur)
    s = settings()
    bus.emit("settings", s)
    return s


# secrets (messaging tokens) never leave this file and are never sent to the browser
def secrets() -> dict:
    return read_json(DATA / "secrets.json", {}) or {}


def save_secrets(patch: dict):
    with _lock:
        cur = secrets()
        for k, v in patch.items():
            if v in (None, ""):
                continue
            cur[k] = v
        write_json(DATA / "secrets.json", cur, private=True)


# ---------------------------------------------------------------- activity feed
def activity(agent: str, text: str, kind: str = "info", ref: str | None = None) -> dict:
    item = {"id": new_id(), "agent": agent, "text": text, "kind": kind, "ref": ref, "t": now()}
    with _lock:
        with open(DATA / "activity.jsonl", "a") as f:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")
    bus.emit("activity", item)
    return item


def recent_activity(limit: int = 200, since: float = 0) -> list[dict]:
    f = DATA / "activity.jsonl"
    if not f.exists():
        return []
    lines = f.read_text().splitlines()[-5000:]
    out = []
    for ln in reversed(lines):
        try:
            it = json.loads(ln)
        except json.JSONDecodeError:
            continue
        if it["t"] < since:
            break
        out.append(it)
        if len(out) >= limit:
            break
    return out


# ---------------------------------------------------------------- counters
def bump(stat: str, n: float = 1, day: str | None = None):
    with _lock:
        f = DATA / "stats.json"
        s = read_json(f, {}) or {}
        d = s.setdefault(day or ph_day(), {})
        d[stat] = round(d.get(stat, 0) + n, 2)
        write_json(f, s)
    bus.emit("stats", today_stats())


def stats_for(day: str) -> dict:
    return (read_json(DATA / "stats.json", {}) or {}).get(day, {})


def today_stats() -> dict:
    return stats_for(ph_day())


def all_stats() -> dict:
    return read_json(DATA / "stats.json", {}) or {}
