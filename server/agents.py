"""Agent roster, live status, the shared BRAIN, and the Claude Code runner every agent uses."""
from __future__ import annotations

import glob
import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
from pathlib import Path

from store import (APP, DATA, SKILL, activity, bus, now, read_json, settings, write_json, new_id)

# ---------------------------------------------------------------- roster
BUILTIN = [
    {"id": "dakie", "name": "DAKIE", "gender": "male", "role": "Manager / Boss", "tag": "Manager",
     "personality": "Friendly and smart boss", "floor": 5, "badge": "#24324f",
     "bio": "Runs the team, approves every step and reports to you.",
     "colors": {"skin": "#f1c19c", "hair": "#3b2418", "shirt": "#24324f", "pants": "#1e2638",
                "shoes": "#2a1a12", "accent": "#d6383c"}, "prop": "clipboard", "hat": None},
    {"id": "lukie", "name": "LUKIE", "gender": "male", "role": "Researcher / Analyst", "tag": "Researcher",
     "personality": "Intelligent researcher", "floor": 4, "badge": "#3f8f5b",
     "bio": "Finds the most viral GTA 6 streams and studies what makes clips blow up.",
     "colors": {"skin": "#e9b48d", "hair": "#8a5a33", "shirt": "#3f8f5b", "pants": "#3a4a63",
                "shoes": "#3b2a20", "accent": "#7a4a2a"}, "prop": "magnifier", "hat": "glasses"},
    {"id": "edith", "name": "EDITH", "gender": "male", "role": "Video Editor", "tag": "Editor",
     "personality": "Master of all edits", "floor": 4, "badge": "#6a3fb5",
     "bio": "Finds the 20 best moments and cuts the clips.",
     "colors": {"skin": "#d9a27a", "hair": "#1f1b1a", "shirt": "#6a3fb5", "pants": "#26262e",
                "shoes": "#e9e9e9", "accent": "#e0413a"}, "prop": "clapper", "hat": "headphones"},
    {"id": "poseo", "name": "POSEO", "gender": "female", "role": "Clip / Content Publisher", "tag": "Publisher",
     "personality": "Smart content writer", "floor": 4, "badge": "#d24c7a",
     "bio": "Writes titles, descriptions, hashtags and SEO, then posts to your platforms.",
     "colors": {"skin": "#f3c6a5", "hair": "#d24c7a", "shirt": "#f2b33d", "pants": "#3d6fb0",
                "shoes": "#ffffff", "accent": "#ff5fa2"}, "prop": "phone", "hat": "ponytail"},
    {"id": "kodah", "name": "KODAH", "gender": "male", "role": "Administrator / System Builder", "tag": "System Builder",
     "personality": "The programmer", "floor": 2, "badge": "#1f8a83",
     "bio": "Builds, fixes and improves the whole system.",
     "colors": {"skin": "#c88c62", "hair": "#2a2a2a", "shirt": "#1f8a83", "pants": "#2d2f3a",
                "shoes": "#f05a3a", "accent": "#f05a3a"}, "prop": "laptop", "hat": "beanie"},
    {"id": "jannet", "name": "JANNET", "gender": "female", "role": "Cleaner / Janitor", "tag": "Janitress",
     "personality": "Neat and clean", "floor": 3, "badge": "#3a9ac0",
     "bio": "Moves published clips' working files to the Trash to keep storage free.",
     "colors": {"skin": "#f0bd94", "hair": "#5a3a22", "shirt": "#7ec8e3", "pants": "#4f7f9e",
                "shoes": "#2a2a2a", "accent": "#f7c948"}, "prop": "broom", "hat": "bandana"},
]
BUILTIN_IDS = [a["id"] for a in BUILTIN]
_roster_lock = threading.RLock()


def _overrides() -> dict:
    return read_json(DATA / "agents.json", {"edits": {}, "custom": []}) or {"edits": {}, "custom": []}


def roster() -> list[dict]:
    ov = _overrides()
    out = []
    for a in BUILTIN:
        a = json.loads(json.dumps(a))
        a.update(ov["edits"].get(a["id"], {}))
        a["builtin"] = True
        a["avatar"] = f"/assets/agents/{a['id']}.png"
        a["wave"] = f"/assets/agents/{a['id']}_wave.gif"
        out.append(a)
    for c in ov["custom"]:
        c = dict(c)
        c.update(ov["edits"].get(c["id"], {}))
        c["builtin"] = False
        out.append(c)
    for a in out:
        a["live"] = LIVE.get(a["id"], {"status": "idle", "task": "Waiting for work"})
    return out


def get_agent(aid: str) -> dict | None:
    return next((a for a in roster() if a["id"] == aid), None)


def edit_agent(aid: str, patch: dict) -> dict:
    allowed = {"nickname", "bio", "responsibilities", "personality", "role", "tag", "floor", "colors",
               "badge", "prop", "hat", "gender", "name"}
    with _roster_lock:
        ov = _overrides()
        e = ov["edits"].setdefault(aid, {})
        for k, v in patch.items():
            if k in allowed:
                e[k] = v
        write_json(DATA / "agents.json", ov)
    a = get_agent(aid)
    bus.emit("agents", roster())
    return a


def add_agent(data: dict) -> dict:
    name = re.sub(r"[^A-Za-z0-9 ]", "", data.get("name", "")).strip().upper()[:16]
    if not name:
        raise ValueError("Name is required")
    aid = re.sub(r"[^a-z0-9]", "", name.lower()) or new_id(6)
    if get_agent(aid):
        aid = f"{aid}{new_id(3)}"
    colors = {"skin": "#e9b48d", "hair": "#2a2a2a", "shirt": "#f5b800", "pants": "#2d2f3a",
              "shoes": "#222222", "accent": "#f5b800"}
    colors.update(data.get("colors") or {})
    agent = {"id": aid, "name": name, "gender": data.get("gender", "male"),
             "role": data.get("role", "Assistant"), "tag": data.get("tag") or data.get("role", "Agent")[:18],
             "personality": data.get("personality", ""), "floor": int(data.get("floor", 4)),
             "badge": data.get("badge") or colors["shirt"], "bio": data.get("bio", ""),
             "responsibilities": data.get("responsibilities", ""), "colors": colors,
             "prop": data.get("prop"), "hat": data.get("hat"),
             "avatar": data.get("avatar") or "", "wave": data.get("wave") or "", "created": now()}
    with _roster_lock:
        ov = _overrides()
        ov["custom"].append(agent)
        write_json(DATA / "agents.json", ov)
    doc = (f"# {name} — {agent['role']}\n\n**Personality:** {agent['personality']}\n\n"
           f"## Responsibilities\n{agent['responsibilities'] or '- (add responsibilities in the profile)'}\n")
    (DATA / "agents" / f"{aid}.md").write_text(doc)
    activity("dakie", f"Welcomed a new teammate: {name} ({agent['role']}).")
    bus.emit("agents", roster())
    return get_agent(aid)


def remove_agent(aid: str):
    if aid in BUILTIN_IDS:
        raise ValueError("Built-in agents can't be removed")
    with _roster_lock:
        ov = _overrides()
        ov["custom"] = [c for c in ov["custom"] if c["id"] != aid]
        ov["edits"].pop(aid, None)
        write_json(DATA / "agents.json", ov)
    bus.emit("agents", roster())


# ---------------------------------------------------------------- live status (drives the 3D office)
LIVE: dict[str, dict] = {}


def set_status(aid: str, status: str, task: str = "", visit: str | None = None):
    """status: working | idle | meeting | waiting | error. visit: an agent id to walk to (e.g. dakie)."""
    LIVE[aid] = {"status": status, "task": task, "visit": visit, "since": now()}
    bus.emit("status", {"id": aid, **LIVE[aid]})


def say(aid: str, text: str, to: str | None = None):
    """Speech bubble in the office (no credits; purely visual)."""
    bus.emit("say", {"id": aid, "text": text[:90], "to": to})


# ---------------------------------------------------------------- BRAIN
BRAIN_INDEX = DATA / "brain" / "index.json"


def _brain_meta() -> dict:
    return read_json(BRAIN_INDEX, {}) or {}


def brain_docs() -> list[dict]:
    docs = []
    for p in sorted((APP / "brain" / "core").glob("*.md")):
        docs.append({"id": f"core/{p.name}", "title": _title(p), "group": "Core workflow",
                     "agents": ["all"], "editable": False, "path": str(p)})
    for a in roster():
        p = APP / "brain" / "agents" / f"{a['id']}.md"
        if not p.exists():
            p = DATA / "agents" / f"{a['id']}.md"
        if p.exists():
            docs.append({"id": f"agent/{a['id']}", "title": _title(p), "group": "Agent playbooks",
                         "agents": [a["id"]], "editable": not a["builtin"], "path": str(p)})
    for p in [SKILL / "SKILL.md", *sorted((SKILL / "references").glob("*.md"))]:
        if p.exists():
            docs.append({"id": f"skill/{p.name}", "title": f"Dakie Clips · {p.stem}", "group": "Skills",
                         "agents": ["all"], "editable": False, "path": str(p)})
    meta = _brain_meta()
    for p in sorted((DATA / "brain" / "uploads").glob("*.md")):
        m = meta.get(p.name, {})
        docs.append({"id": f"upload/{p.name}", "title": m.get("title") or _title(p),
                     "group": m.get("category") or "Uploaded skills & knowledge",
                     "agents": m.get("agents", ["all"]), "editable": True, "path": str(p),
                     "added": m.get("added")})
    for p in sorted((DATA / "brain" / "knowledge").glob("*.md"), reverse=True):
        docs.append({"id": f"knowledge/{p.name}", "title": _title(p), "group": "Knowledge & insights",
                     "agents": ["all"], "editable": True, "path": str(p)})
    for d in docs:
        d["size"] = Path(d["path"]).stat().st_size
    return docs


def _title(p: Path) -> str:
    try:
        for ln in p.read_text().splitlines():
            if ln.startswith("# "):
                return ln[2:].strip()
    except OSError:
        pass
    return p.stem


def brain_read(doc_id: str) -> str:
    d = next((d for d in brain_docs() if d["id"] == doc_id), None)
    if not d:
        raise FileNotFoundError(doc_id)
    return Path(d["path"]).read_text()


def brain_upload(filename: str, content: str, agents: list[str] | None = None,
                 category: str | None = None, title: str | None = None) -> dict:
    if not filename.lower().endswith(".md"):
        raise ValueError("Only .md files can be added to the BRAIN")
    safe = re.sub(r"[^A-Za-z0-9._-]", "-", Path(filename).name)
    p = DATA / "brain" / "uploads" / safe
    p.write_text(content)
    meta = _brain_meta()
    meta[safe] = {"title": title or _title(p), "agents": agents or ["all"],
                  "category": category or "Uploaded skills & knowledge", "added": now()}
    write_json(BRAIN_INDEX, meta)
    who = "everyone" if not agents or "all" in agents else ", ".join(a.upper() for a in agents)
    activity("dakie", f"Added “{meta[safe]['title']}” to the BRAIN for {who}.")
    bus.emit("brain", {})
    return {"id": f"upload/{safe}"}


def brain_save(doc_id: str, content: str, agents=None):
    group, name = doc_id.split("/", 1)
    if group == "upload":
        p = DATA / "brain" / "uploads" / name
        if agents is not None:
            meta = _brain_meta()
            meta.setdefault(name, {})["agents"] = agents
            write_json(BRAIN_INDEX, meta)
    elif group == "knowledge":
        p = DATA / "brain" / "knowledge" / name
    elif group == "agent" and name not in BUILTIN_IDS:
        p = DATA / "agents" / f"{name}.md"
    else:
        raise ValueError("This document is built in. Ask Kodah to change it.")
    p.write_text(content)
    bus.emit("brain", {})


def brain_delete(doc_id: str):
    group, name = doc_id.split("/", 1)
    if group not in ("upload", "knowledge"):
        raise ValueError("Only uploaded documents can be removed")
    p = DATA / "brain" / ("uploads" if group == "upload" else "knowledge") / name
    trash = Path.home() / ".Trash" / f"{p.stem}-{new_id(4)}.md"
    shutil.move(str(p), trash)
    meta = _brain_meta()
    meta.pop(name, None)
    write_json(BRAIN_INDEX, meta)
    bus.emit("brain", {})


def brain_context(aid: str, max_chars: int = 60_000) -> str:
    """The shared brain + this agent's own playbook + documents assigned to it."""
    parts = []
    for d in brain_docs():
        if d["group"] == "Skills":
            continue                       # long; agents read them from disk when needed
        if d["group"] == "Knowledge & insights":
            continue
        if "all" in d["agents"] or aid in d["agents"]:
            if d["group"] == "Agent playbooks" and aid not in d["agents"]:
                continue
            parts.append(f"<<{d['title']}>>\n{Path(d['path']).read_text()}")
    know = sorted((DATA / "brain" / "knowledge").glob("*.md"), reverse=True)[:2]
    for p in know:
        parts.append(f"<<Latest insight: {p.stem}>>\n{p.read_text()[:8000]}")
    a = get_agent(aid) or {}
    me = (f"You are {a.get('name', aid.upper())}"
          + (f" (nickname: {a['nickname']})" if a.get("nickname") else "")
          + f", the {a.get('role', '')} of the Dakie Agent-zee team. Personality: {a.get('personality', '')}.\n"
          + (f"Bio: {a['bio']}\n" if a.get("bio") else "")
          + (f"Extra responsibilities set by the owner:\n{a['responsibilities']}\n" if a.get("responsibilities") else ""))
    text = me + "\n# SHARED BRAIN\n\n" + "\n\n".join(parts)
    return text[:max_chars]


# ---------------------------------------------------------------- Claude Code runner
def claude_bin() -> str | None:
    s = settings().get("claude_bin")
    cands = [s] if s else []
    cands += [shutil.which("claude"), str(Path.home() / ".local/bin/claude"),
              str(Path.home() / ".claude/local/claude"), "/opt/homebrew/bin/claude", "/usr/local/bin/claude"]
    app = sorted(glob.glob(str(Path.home() / "Library/Application Support/Claude/claude-code/*/*/claude.app/Contents/MacOS/claude")),
                 key=lambda p: [int(x) if x.isdigit() else 0 for x in re.split(r"[./]", p.split("claude-code/")[1].split("/")[0])])
    cands += list(reversed(app))
    for c in cands:
        if c and os.path.isfile(c) and os.access(c, os.X_OK):
            return c
    return None


def child_env() -> dict:
    env = {k: v for k, v in os.environ.items()
           if not (k.startswith("CLAUDE_CODE") or k in ("CLAUDECODE", "CLAUDE_AGENT_SDK_VERSION"))}
    env["PATH"] = f"{Path.home()}/.local/bin:/opt/homebrew/bin:/usr/local/bin:" + env.get("PATH", "/usr/bin:/bin")
    return env


_auth_cache = {"t": 0, "v": None}


def claude_status(force=False) -> dict:
    if not force and now() - _auth_cache["t"] < 60 and _auth_cache["v"]:
        return _auth_cache["v"]
    b = claude_bin()
    v = {"bin": b, "loggedIn": False, "version": None}
    if b:
        try:
            v["version"] = subprocess.run([b, "--version"], capture_output=True, text=True, timeout=20,
                                          env=child_env()).stdout.strip()
            out = subprocess.run([b, "auth", "status"], capture_output=True, text=True, timeout=20,
                                 env=child_env()).stdout
            j = json.loads(out[out.find("{"):]) if "{" in out else {}
            v["loggedIn"] = bool(j.get("loggedIn"))
            v["authMethod"] = j.get("authMethod")
        except Exception as e:  # noqa: BLE001
            v["error"] = str(e)[:200]
    _auth_cache.update(t=now(), v=v)
    return v


RUNNING: dict[str, subprocess.Popen] = {}


class ClaudeError(RuntimeError):
    pass


# Claude plan usage limits ("5-hour limit reached · resets 3pm", "usage limit reached|1764212400", …)
# and API quota errors. When one shows up, the workflow stops itself instead of failing the stream.
LIMIT_RE = re.compile(r"usage limit|limit reached|hit your (usage )?limit|rate[_ -]?limit|out of extra usage|"
                      r"weekly limit|5-hour limit|quota exceeded|quotaExceeded|credit balance is too low", re.I)


class LimitError(ClaudeError):
    """Claude (or a platform) said a usage limit is reached. resets_at: epoch seconds when known."""

    def __init__(self, msg: str, resets_at: float | None = None):
        super().__init__(msg)
        self.resets_at = resets_at


def is_limit(err) -> bool:
    return isinstance(err, LimitError) or bool(LIMIT_RE.search(str(err)))


def limit_reset_time(text: str, info: dict | None = None) -> float | None:
    """When the limit resets, from the rate-limit event or the message text; None if unknown."""
    info = info or {}
    for k in ("resetsAt", "resets_at", "reset_at"):
        v = info.get(k)
        if isinstance(v, (int, float)) and v > 1e9:
            return float(v / 1000 if v > 1e12 else v)
    if m := re.search(r"\|(\d{10})\b", text or ""):
        return float(m[1])
    m = re.search(r"resets?\s+(?:at\s+)?(\d{1,2})(?::(\d{2}))?\s*(am|pm)?(?:\s*\(([\w/+-]+)\))?", text or "", re.I)
    if not m:
        return None
    import datetime as dt
    from zoneinfo import ZoneInfo
    try:
        tz = ZoneInfo(m[4]) if m[4] else None
    except Exception:  # noqa: BLE001
        tz = None
    h, mi = int(m[1]), int(m[2] or 0)
    if m[3]:
        h = h % 12 + (12 if m[3].lower() == "pm" else 0)
    if h > 23 or mi > 59:
        return None
    cur = dt.datetime.now(tz).astimezone(tz) if tz else dt.datetime.now().astimezone()
    t = cur.replace(hour=h, minute=mi, second=0, microsecond=0)
    if t <= cur:
        t += dt.timedelta(days=1)
    return t.timestamp()


def run_claude(aid: str, prompt: str, *, cwd: Path, tools: list[str], log: Path,
               model: str | None = None, add_dirs: list[Path] = (), resume: str | None = None,
               permission: str = "acceptEdits", on_event=None, run_key: str | None = None,
               timeout: int = 3 * 3600, system_extra: str = "", deny: list[str] = ()) -> dict:
    """Run one headless Claude Code turn as agent `aid`. Returns {text, session_id, cost, turns}."""
    b = claude_bin()
    if not b:
        raise ClaudeError("Claude Code CLI not found. Settings → Claude engine.")
    st = claude_status()
    if not st.get("loggedIn"):
        raise ClaudeError("Claude Code is not signed in. Open Terminal and run: agentzee login")
    model = model or settings()["models"].get(aid, "sonnet")
    cmd = [b, "-p", "--output-format", "stream-json", "--verbose", "--model", model,
           "--permission-mode", permission,
           "--append-system-prompt", brain_context(aid) + ("\n\n" + system_extra if system_extra else "")]
    if tools:
        cmd += ["--allowedTools", ",".join(tools)]
    deny = list(deny) + [f"Read({Path.home()}/DakieClips/accounts/**)", f"Edit({Path.home()}/DakieClips/accounts/**)",
                         f"Read({DATA}/secrets.json)", "Bash(dakie publish run:*)", "Bash(dakie publish setup:*)"]
    cmd += ["--disallowedTools", ",".join(deny)]
    for d in add_dirs:
        cmd += ["--add-dir", str(d)]
    if resume:
        cmd += ["--resume", resume]
    log.parent.mkdir(parents=True, exist_ok=True)
    out = {"text": "", "session_id": resume, "cost": 0.0, "turns": 0, "is_error": False}
    rate, raw_tail = {}, []                       # last rate-limit info, last non-JSON lines (errors)
    with open(log, "a") as lf:
        lf.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {aid} ({model})\n{prompt[:4000]}\n-----\n")
        p = subprocess.Popen(cmd, cwd=str(cwd), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                             stderr=subprocess.STDOUT, text=True, env=child_env(), start_new_session=True)
        key = run_key or f"{aid}-{new_id(4)}"
        RUNNING[key] = p
        timer = threading.Timer(timeout, lambda: _kill(p))
        timer.start()
        try:
            p.stdin.write(prompt)
            p.stdin.close()
            for line in p.stdout:
                lf.write(line)
                lf.flush()
                try:
                    ev = json.loads(line)
                except json.JSONDecodeError:
                    raw_tail = (raw_tail + [line.strip()])[-20:]
                    continue
                if not isinstance(ev, dict):
                    continue
                if ev.get("type") == "rate_limit_event":
                    rate = ev.get("rate_limit_info") or ev.get("info") or {}
                if ev.get("type") == "system" and ev.get("session_id"):
                    out["session_id"] = ev["session_id"]
                if ev.get("type") == "result":
                    out["text"] = ev.get("result") or ""
                    out["cost"] = ev.get("total_cost_usd") or 0
                    out["turns"] = ev.get("num_turns") or 0
                    out["is_error"] = bool(ev.get("is_error"))
                    out["session_id"] = ev.get("session_id") or out["session_id"]
                if on_event:
                    on_event(ev)
            p.wait()
        finally:
            timer.cancel()
            RUNNING.pop(key, None)
    failed = out["is_error"] or (p.returncode not in (0, None) and not out["text"])
    said = out["text"] + "\n" + "\n".join(raw_tail)
    if failed and (LIMIT_RE.search(said) or rate.get("status") == "rejected"):
        msg = (out["text"] or next((x for x in reversed(raw_tail) if LIMIT_RE.search(x)), "") or
               "Claude usage limit reached")[:400]
        raise LimitError(msg, limit_reset_time(said, rate))
    if p.returncode not in (0, None) and not out["text"]:
        raise ClaudeError(f"Claude exited with code {p.returncode} (see {log.name})")
    if out["is_error"]:
        raise ClaudeError(out["text"][:400] or "Claude returned an error")
    return out


def _kill(p: subprocess.Popen):
    try:
        os.killpg(p.pid, signal.SIGTERM)
    except (ProcessLookupError, PermissionError):
        pass


def stop_run(key: str) -> bool:
    p = RUNNING.get(key)
    if p:
        _kill(p)
        return True
    return False


def extract_json(text: str):
    """Pull the last JSON object/array out of a model reply."""
    m = re.findall(r"```(?:json)?\s*([\[{].*?[\]}])\s*```", text, re.S)
    cands = m or []
    if not cands:
        for opener, closer in (("{", "}"), ("[", "]")):
            i, j = text.find(opener), text.rfind(closer)
            if i != -1 and j > i:
                cands.append(text[i:j + 1])
    for c in reversed(cands):
        try:
            return json.loads(c)
        except json.JSONDecodeError:
            continue
    raise ValueError("No JSON in reply")
