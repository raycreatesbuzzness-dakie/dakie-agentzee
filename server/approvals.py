"""Approval requests between agents, Dakie and the owner."""
from __future__ import annotations

import threading
import time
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
    d = settings()["approvals"].get(kind, "owner")
    if d == "timed" and kind not in REVIEWERS:   # Dakie can't review this kind: it stays with you
        return "owner"
    return d


def takeover_minutes() -> float:
    try:
        return max(1.0, float(settings().get("takeover_min", 5)))
    except (TypeError, ValueError):
        return 5.0


def _fmt_min(m: float) -> str:
    return f"{int(m)} min" if m == int(m) else f"{m:g} min"


def request(kind: str, agent: str, title: str, summary: str, payload: dict | None = None,
            job: str | None = None) -> dict:
    a = {"id": new_id(6), "kind": kind, "label": LABEL.get(kind, kind), "agent": agent, "title": title,
         "summary": summary, "payload": payload or {}, "job": job, "status": "pending",
         "decider": decider_for(kind), "created": now(), "history": []}
    if a["decider"] == "timed":
        a["takeover_min"] = takeover_minutes()
        a["takeover_at"] = a["created"] + a["takeover_min"] * 60
    with _lock:
        items = _all()
        items.append(a)
        _save(items)
    ag = get_agent(agent) or {"name": agent.upper()}
    if a["decider"] == "timed":
        wait = f"waiting for your approval (Dakie takes over in {_fmt_min(a['takeover_min'])})"
    else:
        wait = f"waiting for {'Dakie' if a['decider'] == 'dakie' else 'your'} approval"
    activity(agent, f"{title} — {wait}", kind="approval", ref=a["id"])
    set_status(agent, "waiting", f"Waiting for approval: {LABEL.get(kind, kind)}", visit="dakie")
    say(agent, f"{LABEL.get(kind, kind)} ready. Approve?", to="dakie")
    bus.emit("approvals", {"pending": len(listing("pending"))})
    if a["decider"] == "dakie" and kind in REVIEWERS:
        threading.Thread(target=_dakie_review, args=(a["id"],), daemon=True).start()
    elif a["decider"] == "timed":
        notify.send(f"{ag['name']} needs your approval",
                    f"{title}\n{summary[:600]}\n\n⏱ You have {_fmt_min(a['takeover_min'])}. If you don't answer, "
                    "Dakie takes over: he reviews it and picks the best ones himself. Your answer wins if you reply first.",
                    approval_id=a["id"])
    else:
        notify.send(f"{ag['name']} needs your approval", f"{title}\n{summary[:600]}", approval_id=a["id"])
    return a


# ---------------------------------------------------------------- "I decide, Dakie after N min"
_reviewing: set = set()           # approval ids Dakie is reviewing in this process


def _start_review(aid: str):
    with _lock:
        if aid in _reviewing:
            return
        _reviewing.add(aid)
    threading.Thread(target=_dakie_review, args=(aid,), daemon=True).start()


def check_takeovers(t: float | None = None) -> list:
    """Hand overdue "timed" approvals to Dakie. The deadline is saved in approvals.json, so this
    also works after a restart. Returns the ids taken over."""
    t = now() if t is None else t
    taken = []
    with _lock:
        items = _all()
        for a in items:
            if a["status"] == "pending" and a.get("decider") == "timed" and a.get("takeover_at", 0) <= t:
                mins = _fmt_min(a.get("takeover_min", 5))
                a["decider"] = "dakie"
                a["taken_over"] = t
                a["history"] = a["history"] + [{"by": "dakie", "decision": "took over", "t": t,
                                                "note": f"No answer in {mins}"}]
                taken.append(a)
        if taken:
            _save(items)
    for a in taken:
        mins = _fmt_min(a.get("takeover_min", 5))
        bus.emit("approval", a)
        activity("dakie", f"No answer on “{a['title']}” after {mins}. I'm taking over and picking the best ones.",
                 kind="approval", ref=a["id"])
        notify.send("Dakie took over", f"{a['title']}\nNo answer in {mins}, so Dakie is reviewing it now.")
        _start_review(a["id"])
    return [a["id"] for a in taken]


def _watch():
    # after a restart: resume Dakie reviews that were cut off mid-way
    for a in listing("pending"):
        if a.get("decider") == "dakie" and a["kind"] in REVIEWERS:
            _start_review(a["id"])
    while True:
        try:
            check_takeovers()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(10)


def start():
    threading.Thread(target=_watch, daemon=True, name="approval-takeover").start()


def _dakie_review(aid: str):
    a = get(aid)
    if not a or a["status"] != "pending":
        _reviewing.discard(aid)
        return
    set_status("dakie", "working", f"Reviewing {a['label'].lower()}")
    try:
        r = REVIEWERS[a["kind"]](a)
        try:
            decide(aid, r["decision"], by="dakie", note=r.get("note", ""), data=r.get("data"))
        except AlreadyDecided:        # the owner answered while Dakie was thinking: the owner wins
            activity("dakie", f"You decided “{a['title']}” first, so I dropped my pick.", ref=aid)
    except Exception as e:  # noqa: BLE001 — Dakie couldn't decide: hand it to the owner
        traceback.print_exc()
        cur = get(aid)
        if not cur or cur["status"] != "pending":
            return
        _update(aid, decider="owner")
        activity("dakie", f"I couldn't review “{a['title']}” myself ({str(e)[:140]}). Sending it to you.",
                 kind="error", ref=aid)
        notify.send("Dakie needs you", f"{a['title']}\nDakie's review failed: {str(e)[:200]}", approval_id=aid)
    finally:
        _reviewing.discard(aid)
        set_status("dakie", "working", "Supervising the team")


class AlreadyDecided(ValueError):
    pass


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
        raise AlreadyDecided(f"Already {a['status']} by {'you' if a.get('decided_by') == 'owner' else 'Dakie'}")
    if by == "dakie" and a["kind"] in OWNER_ONLY:
        raise PermissionError("Only the owner can approve this")
    if decision not in ("approved", "rejected", "revise"):
        raise ValueError("decision must be approved, rejected or revise")
    with _lock:                       # check-and-set in one step, so the first answer wins
        items = _all()
        a = next(x for x in items if x["id"] == aid)
        if a["status"] != "pending":
            raise AlreadyDecided(f"Already {a['status']} by {'you' if a.get('decided_by') == 'owner' else 'Dakie'}")
        a.update(status=decision, decided_by=by, decided=now(), note=note, result=data or {},
                 history=a["history"] + [{"by": by, "decision": decision, "note": note, "t": now()}])
        _save(items)
    bus.emit("approval", a)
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
