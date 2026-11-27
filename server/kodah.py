"""KODAH's chat: a Claude Code session inside Agent-zee (new session, resume, stream, stop)."""
from __future__ import annotations

import threading
import traceback

import approvals
from agents import ClaudeError, run_claude, say, set_status, stop_run
from store import APP, DAKIE, DATA, PROJECTS, SKILL, activity, bus, new_id, now, read_json, settings, write_json

DIR = DATA / "kodah"
TOOLS = ["Read", "Write", "Edit", "MultiEdit", "Glob", "Grep", "WebSearch", "WebFetch", "TodoWrite",
         "Bash(dakie:*)", "Bash(git status:*)", "Bash(git diff:*)", "Bash(git log:*)", "Bash(git add:*)",
         "Bash(git commit:*)", "Bash(python3:*)", "Bash(ls:*)", "Bash(cat:*)", "Bash(grep:*)",
         "Bash(node:*)", "Bash(curl -s http://localhost:4747:*)", "Bash(mkdir:*)", "Bash(cp:*)", "Bash(mv:*)",
         "Bash(~/.dakie_clips/venv/bin/python:*)", "Bash(~/.dakie_clips/venv/bin/pip install:*)"]
BUSY: dict[str, bool] = {}


def _f(sid):
    return DIR / f"{sid}.json"


def sessions() -> list[dict]:
    out = []
    for p in DIR.glob("*.json"):
        s = read_json(p, {}) or {}
        if s:
            out.append({k: s.get(k) for k in ("id", "title", "created", "updated", "origin")} |
                       {"busy": BUSY.get(s["id"], False), "count": len(s.get("messages", []))})
    return sorted(out, key=lambda s: -(s["updated"] or 0))


def get(sid: str) -> dict:
    s = read_json(_f(sid))
    if not s:
        raise KeyError(sid)
    s["busy"] = BUSY.get(sid, False)
    return s


def new(title: str = "New session", origin: str = "owner") -> dict:
    s = {"id": new_id(8), "title": title, "created": now(), "updated": now(), "claude_session": None,
         "messages": [], "origin": origin}
    write_json(_f(s["id"]), s)
    bus.emit("kodah_sessions", sessions())
    return s


def delete(sid: str):
    p = _f(sid)
    if p.exists():
        p.rename(DIR / f"{sid}.deleted")
    bus.emit("kodah_sessions", sessions())


def send(sid: str, text: str, big: bool = False) -> dict:
    s = get(sid)
    if BUSY.get(sid):
        raise ValueError("Kodah is still working on the last message. Stop it first or wait.")
    msg = {"id": new_id(6), "role": "owner", "text": text, "t": now()}
    s["messages"].append(msg)
    if s["title"] == "New session":
        s["title"] = text.strip().splitlines()[0][:60]
    s["updated"] = now()
    write_json(_f(sid), s)
    BUSY[sid] = True
    bus.emit("kodah", {"session": sid, "event": "user", "message": msg})
    bus.emit("kodah_sessions", sessions())
    threading.Thread(target=_run, args=(sid, text, big), daemon=True).start()
    return msg


def _run(sid: str, text: str, big: bool = False):
    s = get(sid)
    reply = {"id": new_id(6), "role": "kodah", "text": "", "steps": [], "t": now()}
    set_status("kodah", "working", "Coding: " + s["title"][:40])
    say("kodah", "On it!")
    activity("kodah", f"Started: {s['title'][:90]}", ref=sid)

    def on_event(ev):
        t = ev.get("type")
        if t == "assistant":
            for c in (ev.get("message") or {}).get("content", []):
                if c.get("type") == "text" and c.get("text"):
                    reply["text"] += ("\n\n" if reply["text"] else "") + c["text"]
                    bus.emit("kodah", {"session": sid, "event": "text", "text": c["text"]})
                elif c.get("type") == "tool_use":
                    inp = c.get("input") or {}
                    label = inp.get("command") or inp.get("file_path") or inp.get("pattern") or inp.get("url") \
                        or inp.get("description") or ""
                    step = {"tool": c.get("name"), "label": str(label)[:200], "id": c.get("id")}
                    reply["steps"].append(step)
                    bus.emit("kodah", {"session": sid, "event": "tool", "step": step})
        elif t == "user":
            for c in (ev.get("message") or {}).get("content", []) if isinstance((ev.get("message") or {}).get("content"), list) else []:
                if c.get("type") == "tool_result" and c.get("is_error"):
                    bus.emit("kodah", {"session": sid, "event": "tool_error", "id": c.get("tool_use_id"),
                                       "text": str(c.get("content"))[:300]})

    try:
        model = settings().get("kodah_big_model", "opus") if big else None   # None = Kodah's usual model
        r = run_claude("kodah", text, cwd=APP, tools=TOOLS, log=DIR / f"{sid}.log", model=model,
                       add_dirs=[SKILL, DATA, PROJECTS], resume=s.get("claude_session"), on_event=on_event,
                       permission=settings().get("kodah_permission", "acceptEdits"), run_key=f"kodah-{sid}",
                       system_extra=("You are chatting with the owner inside the Agent-zee UI (localhost). The app code "
                                     f"is the dakie-agentzee repo at {APP}; the clipping engine is the dakie-clips repo at {SKILL} (pipeline code in scripts/dakie). After code changes to "
                                     "agentzee/server, tell the owner to click Restart server in Settings. Reply in short, "
                                     "plain language with what you changed and how to check it."))
        if r["text"] and r["text"] not in reply["text"]:
            reply["text"] += ("\n\n" if reply["text"] else "") + r["text"]
        reply["cost"] = r.get("cost")
        reply["model"] = model or settings()["models"].get("kodah", "sonnet")
        s = get(sid)
        s["claude_session"] = r.get("session_id") or s.get("claude_session")
        activity("kodah", f"Finished: {s['title'][:90]}", kind="published", ref=sid)
        say("kodah", "Done! ✅")
    except ClaudeError as e:
        reply["text"] += f"\n\n⚠️ {e}"
        reply["error"] = True
        activity("kodah", f"Couldn't finish “{s['title'][:60]}”: {str(e)[:160]}", kind="error", ref=sid)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        reply["text"] += f"\n\n⚠️ {e}"
        reply["error"] = True
    finally:
        s = get(sid)
        s["messages"].append(reply)
        s["updated"] = now()
        s.pop("busy", None)
        write_json(_f(sid), s)
        BUSY[sid] = False
        set_status("kodah", "idle", "Waiting for your next request")
        bus.emit("kodah", {"session": sid, "event": "done", "message": reply})
        bus.emit("kodah_sessions", sessions())


def stop(sid: str) -> bool:
    return stop_run(f"kodah-{sid}")


# Dakie's change requests: the owner approves them, then Kodah gets a fresh session with the brief.
def on_system_change(a):
    if a["status"] != "approved":
        activity("dakie", f"OK, Kodah won't work on: {a['title']}")
        return
    s = new(a["title"].replace("Fix request for Kodah: ", "Fix: ")[:60], origin="dakie")
    activity("dakie", "You approved it. Kodah is on it.", ref=s["id"])
    send(s["id"], a["payload"].get("prompt") or a["summary"])


def request_change(title: str, prompt: str, by: str = "dakie") -> dict:
    return approvals.request("system_change", by, title, prompt[:800] + "\n\nApprove to let Kodah build it.",
                             {"prompt": prompt})


approvals.HANDLERS["system_change"] = on_system_change
