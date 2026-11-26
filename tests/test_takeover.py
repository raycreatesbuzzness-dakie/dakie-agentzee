"""Tests for the "I decide, Dakie after N min" approval mode.

Runs against a temporary data folder with a fake Dakie reviewer: no Claude calls, no real approvals.
    python3 tests/test_takeover.py
"""
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import store  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="agentzee-test-"))
store.DATA = TMP
import approvals  # noqa: E402

approvals.FILE = TMP / "approvals.json"
SENT = []
approvals.notify.send = lambda title, text, approval_id=None: SENT.append((title, text, approval_id))
approvals.set_status = lambda *a, **k: None
approvals.say = lambda *a, **k: None
approvals.activity = lambda *a, **k: None
store.save_settings({"notify": {"mac": False, "telegram": False, "whatsapp": False}})

DECIDED = []
approvals.HANDLERS["top10"] = lambda a: DECIDED.append((a["id"], a["decided_by"], a["result"]))
SLOW = threading.Event()


def fake_review(a):
    if SLOW.is_set():
        time.sleep(1.0)
    return {"decision": "approved", "note": "Dakie's pick", "data": {"selected": [3, 1, 2]}}


approvals.REVIEWERS["top10"] = fake_review


def wait_until(cond, t=5):
    end = time.time() + t
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.05)
    return False


def new_top10():
    return approvals.request("top10", "edith", "Top 20 moments: test", "Pick 10 of 20.", {"moments": [], "pick": 10})


def test_defaults():
    s = store.settings()
    assert s["approvals"]["top10"] == "timed", s["approvals"]
    assert s["takeover_min"] == 5


def test_request_sets_deadline_and_alert():
    SENT.clear()
    a = new_top10()
    assert a["decider"] == "timed"
    assert abs(a["takeover_at"] - (a["created"] + 300)) < 1
    assert "Dakie takes over" in SENT[-1][1] and "5 min" in SENT[-1][1], SENT[-1]
    assert SENT[-1][2] == a["id"]          # Telegram approve/reject buttons still attached


def test_no_takeover_before_deadline():
    a = new_top10()
    assert a["id"] not in approvals.check_takeovers(a["created"] + 299)
    assert approvals.get(a["id"])["status"] == "pending"


def test_dakie_takes_over_after_deadline():
    a = new_top10()
    assert a["id"] in approvals.check_takeovers(a["created"] + 301)
    assert wait_until(lambda: approvals.get(a["id"])["status"] == "approved")
    b = approvals.get(a["id"])
    assert b["decided_by"] == "dakie" and b["result"]["selected"] == [3, 1, 2] and b.get("taken_over")
    assert wait_until(lambda: any(d[0] == a["id"] for d in DECIDED))   # pipeline continues


def test_owner_first_wins():
    a = new_top10()
    approvals.decide(a["id"], "approved", by="owner", data={"selected": [9, 8]})
    assert a["id"] not in approvals.check_takeovers(a["created"] + 9999)
    b = approvals.get(a["id"])
    assert b["decided_by"] == "owner" and b["result"]["selected"] == [9, 8]


def test_owner_wins_while_dakie_is_thinking():
    SLOW.set()
    try:
        a = new_top10()
        approvals.check_takeovers(a["created"] + 301)
        time.sleep(0.2)                     # Dakie is mid-review
        approvals.decide(a["id"], "approved", by="owner", data={"selected": [7]})
        time.sleep(1.3)                     # Dakie finishes and must not overwrite
        b = approvals.get(a["id"])
        assert b["decided_by"] == "owner" and b["result"]["selected"] == [7], b
        assert b["decider"] == "dakie"      # not handed back to "owner" as a failure
        assert sum(1 for d in DECIDED if d[0] == a["id"]) == 1
    finally:
        SLOW.clear()


def test_survives_restart():
    a = new_top10()
    approvals._reviewing.clear()            # fresh process: nothing in memory, only approvals.json
    on_disk = approvals.get(a["id"])
    assert on_disk["decider"] == "timed" and on_disk["takeover_at"]
    assert a["id"] in approvals.check_takeovers(on_disk["takeover_at"] + 1)
    assert wait_until(lambda: approvals.get(a["id"]).get("decided_by") == "dakie")


def test_adjustable_minutes():
    store.save_settings({"takeover_min": 12})
    try:
        SENT.clear()
        a = new_top10()
        assert abs(a["takeover_at"] - (a["created"] + 720)) < 1
        assert "12 min" in SENT[-1][1]
    finally:
        store.save_settings({"takeover_min": 5})


def test_owner_only_kinds_never_timed():
    store.save_settings({"approvals": {"publish_run": "timed"}})
    try:
        assert approvals.decider_for("rights") == "owner"
        assert approvals.decider_for("publish_run") == "owner"   # Dakie has no reviewer for it → stays yours
    finally:
        store.save_settings({"approvals": {"publish_run": "owner"}})


if __name__ == "__main__":
    tests = [v for k, v in list(globals().items()) if k.startswith("test_")]
    for t in tests:
        t()
        print("ok  ", t.__name__)
    print(f"{len(tests)} passed (temp data: {TMP})")
