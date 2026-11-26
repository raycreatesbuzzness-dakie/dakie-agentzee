"""Approval requests between agents, Dakie and the owner."""
from __future__ import annotations

import threading
import traceback

import notify
from agents import get_agent, say, set_status
from store import DATA, _lock, activity, bus, new_id, now, read_json, settings, write_json

FILE = DATA / "approvals.json"
OWNER_ONLY = {"system_change", "rights"}         # Dakie can never approve these on his own
LABEL = {"research_plan": "Daily stream plan", "top10": "Top 10 moments", "final_clips": "Finished clips",
         "publish_meta": "Titles, captions & SEO", "publish_run": "Publish plan", "cleanup": "Cleanup",
         "system_change": "System change", "rights": "Rights check"}

HANDLERS: dict = {}       # kind -> fn(approval) called after a decision
REVIEWERS: dict = {}      # kind -> fn(approval) -> {"decision", "note", "data"} (Dakie's AI/rule review)


def _all() -> list[dict]:
    return read_json(FILE, []) or []


def _save(items):
    write_json(FILE, items[-1000:])


def get(aid: str) -> dict | None:
    return next((a for a in _all() if a["id"] == aid), None)


def listing(status: str | None = None) -> list[dict]:
    items = _all()
    if status:
        items = [a for a in items if a["status"] == status]
    return list(reversed(items))


def decider_for(kind: str) -> str:
    if kind in OWNER_ONLY:
        return "owner"
    return settings()["approvals"].get(kind, "owner")


def request(kind: str, agent: str, title: str, summary: str, payload: dict | None = None,
            job: str | None = None) -> dict:
    a = {"id": new_id(6), "kind": kind, "label": LABEL.get(kind, kind), "agent": agent, "title": title,
         "summary": summary, "payload": payload or {}, "job": job, "status": "pending",
         "decider": decider_for(kind), "created": now(), "history": []}
    with _lock:
        items = _all()
        items.append(a)
        _save(items)
    ag = get_agent(agent) or {"name": agent.upper()}
    activity(agent, f"{title} — waiting for {'Dakie' if a['decider'] == 'dakie' else 'your'} approval",
             kind="approval", ref=a["id"])
    set_status(agent, "waiting", f"Waiting for approval: {LABEL.get(kind, kind)}", visit="dakie")
    say(agent, f"{LABEL.get(kind, kind)} ready. Approve?", to="dakie")
    bus.emit("approvals", {"pending": len(listing("pending"))})
    if a["decider"] == "dakie" and kind in REVIEWERS:
        threading.Thread(target=_dakie_review, args=(a["id"],), daemon=True).start()
    else:
        notify.send(f"{ag['name']} needs your approval", f"{title}\n{summary[:600]}", approval_id=a["id"])
    return a


def _dakie_review(aid: str):
    a = get(aid)
    set_status("dakie", "working", f"Reviewing {a['label'].lower()}")
    try:
        r = REVIEWERS[a["kind"]](a)
        decide(aid, r["decision"], by="dakie", note=r.get("note", ""), data=r.get("data"))
    except Exception as e:  # noqa: BLE001 — Dakie couldn't decide: hand it to the owner
        traceback.print_exc()
        _update(aid, decider="owner")
        activity("dakie", f"I couldn't review “{a['title']}” myself ({str(e)[:140]}). Sending it to you.",
                 kind="error", ref=aid)
        notify.send("Dakie needs you", f"{a['title']}\nDakie's review failed: {str(e)[:200]}", approval_id=aid)
    finally:
        set_status("dakie", "working", "Supervising the team")


def _update(aid: str, **patch) -> dict:
    with _lock:
        items = _all()
        for a in items:
            if a["id"] == aid:
                a.update(patch)
                _save(items)
                bus.emit("approval", a)
                return a
    raise KeyError(aid)


def decide(aid: str, decision: str, by: str = "owner", note: str = "", data: dict | None = None) -> dict:
    """decision: approved | rejected | revise. `data` carries choices (e.g. selected ranks)."""
    a = get(aid)
    if not a:
        raise KeyError(f"No approval {aid}")
    if a["status"] != "pending":
        raise ValueError(f"Already {a['status']}")
    if by == "dakie" and a["kind"] in OWNER_ONLY:
        raise PermissionError("Only the owner can approve this")
    if decision not in ("approved", "rejected", "revise"):
        raise ValueError("decision must be approved, rejected or revise")
    a = _update(aid, status=decision, decided_by=by, decided=now(), note=note,
                result=data or {}, history=a["history"] + [{"by": by, "decision": decision, "note": note, "t": now()}])
    who = "dakie" if by == "dakie" else "owner"
    verb = {"approved": "Approved", "rejected": "Rejected", "revise": "Sent back for changes"}[decision]
    activity(who, f"{verb}: {a['title']}" + (f" — {note}" if note else ""), kind=decision, ref=aid)
    say("dakie", {"approved": "Approved! Go for it.", "rejected": "Not this one.",
                  "revise": "Almost — fix a few things."}[decision], to=a["agent"])
    if a["agent"] == "dakie":
        set_status("dakie", "working", "Supervising the team")
    else:
        set_status(a["agent"], "working" if decision != "rejected" else "idle",
                   {"approved": "Approved: continuing", "revise": "Applying Dakie's notes",
                    "rejected": "Got feedback"}[decision])
    bus.emit("approvals", {"pending": len(listing("pending"))})
    h = HANDLERS.get(a["kind"])
    if h:
        threading.Thread(target=_safe_handler, args=(h, a), daemon=True).start()
    return a


def _safe_handler(h, a):
    try:
        h(a)
    except Exception as e:  # noqa: BLE001
        traceback.print_exc()
        activity("dakie", f"Something went wrong after “{a['title']}”: {str(e)[:200]}", kind="error", ref=a["id"])
