"""Tests for the workflow switch: usage limit stops everything, Pause / Stop / Continue per stream and for all.

Temporary data folder, fake stages and a fake Claude: nothing real runs.
    python3 tests/test_workflow_switch.py
"""
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "server"))
import store  # noqa: E402

TMP = Path(tempfile.mkdtemp(prefix="agentzee-test-"))
store.DATA = TMP
import agents  # noqa: E402
import pipeline  # noqa: E402

pipeline.JOBS = TMP / "jobs.json"
pipeline.WF = TMP / "workflow.json"
pipeline.set_status = lambda *a, **k: None
pipeline.activity = lambda *a, **k: None
SENT, PROBLEMS = [], []
pipeline.notify.send = lambda title, text, approval_id=None: SENT.append(title)
pipeline.report_problem = lambda *a, **k: PROBLEMS.append(a)
store.save_settings({"notify": {"mac": False, "telegram": False, "whatsapp": False}})

MODE = {"scan": "sleep"}
STARTED = threading.Event()
RAN = []


def fake_scan(j):
    RAN.append(j["id"])
    if MODE["scan"] == "limit":
        raise agents.LimitError("You've hit your limit · resets 3pm (Asia/Manila)", resets_at=time.time() + 2)
    p = subprocess.Popen(["sleep", "30"], start_new_session=True)
    pipeline._current["proc"] = p
    STARTED.set()
    if p.wait() != 0:
        raise RuntimeError(f"dakie scan exited {p.returncode}")
    return "top20"


def fake_top20(j):
    return "WAIT"


pipeline.RUNNERS["scan"] = fake_scan
pipeline.RUNNERS["top20"] = fake_top20
pipeline.write_json(pipeline.JOBS, [])
threading.Thread(target=pipeline.worker, daemon=True).start()


def new_job(jid):
    pipeline.write_json(pipeline.JOBS, [{"id": jid, "status": "running", "stage": "scan", "title": "t " + jid,
                                         "history": [], "project": ""}])
    pipeline._wake.set()


def wait_for(cond, s=6):
    for _ in range(int(s * 20)):
        if cond():
            return True
        time.sleep(0.05)
    return False


def test_reset_time_parsing():
    assert agents.limit_reset_time("Claude AI usage limit reached|1764212400") == 1764212400
    assert agents.limit_reset_time("", {"resetsAt": 1764212400}) == 1764212400
    t = agents.limit_reset_time("5-hour limit reached ∙ resets 3pm (Asia/Manila)")
    assert t and 0 < t - time.time() <= 86400
    assert agents.limit_reset_time("something else broke") is None
    assert agents.is_limit(RuntimeError("Claude AI usage limit reached|1764212400"))
    assert not agents.is_limit(RuntimeError("dakie scan failed (exit 1)"))


def test_limit_stops_workflow_and_resumes_itself():
    pipeline.set_workflow("continue")
    MODE["scan"] = "limit"; SENT.clear(); PROBLEMS.clear(); RAN.clear()
    new_job("L1")
    assert wait_for(lambda: pipeline.workflow().get("by") == "limit"), pipeline.workflow()
    w, j = pipeline.workflow(), pipeline.job("L1")
    assert w["state"] == "stopped" and w["resume_at"]
    assert j["status"] == "running" and j["stage"] == "scan", j       # not failed, same step
    assert SENT and not PROBLEMS, "owner told, no fix request for Kodah"
    n = len(RAN)
    time.sleep(1.0)
    assert len(RAN) == n, "nothing runs while stopped"
    MODE["scan"] = "sleep"; STARTED.clear()
    pipeline.write_json(pipeline.WF, {**pipeline.workflow(), "resume_at": time.time() - 1})
    pipeline._wake.set()
    # the idle loop checks every 30 s; nudge it the way the timer would
    assert wait_for(lambda: pipeline._limit_resume_due() is False or STARTED.is_set(), 40)
    assert wait_for(STARTED.is_set, 40), "continued by itself after the reset"
    assert pipeline.workflow()["state"] == "running"


def test_owner_stop_one_stream():
    assert wait_for(lambda: pipeline._current["job"] == "L1")
    pipeline.control("L1", "stop")
    assert wait_for(lambda: pipeline._current["job"] is None)
    j = pipeline.job("L1")
    assert j["status"] == "paused" and j["stage"] == "scan", j
    assert not PROBLEMS
    STARTED.clear()
    pipeline.control("L1", "continue")
    assert wait_for(STARTED.is_set), "continue reruns the stopped step"


def test_owner_pause_keeps_finished_step():
    pipeline.control("L1", "pause")                   # pause while the step runs
    pipeline._current["proc"].terminate()             # make the fake step end... as a failure
    assert wait_for(lambda: pipeline._current["job"] is None)
    j = pipeline.job("L1")
    assert j["status"] == "paused", j                 # paused stream is never marked stuck
    assert not PROBLEMS


def test_pause_all_and_stop_all():
    pipeline.set_workflow("pause")
    STARTED.clear(); RAN.clear()
    pipeline.control("L1", "continue")
    time.sleep(1.0)
    assert not RAN, "paused workflow starts nothing new"
    pipeline.set_workflow("continue")
    assert wait_for(STARTED.is_set)
    pipeline.set_workflow("stop")
    assert wait_for(lambda: pipeline._current["job"] is None)
    j = pipeline.job("L1")
    assert j["status"] == "running" and j["stage"] == "scan" and not PROBLEMS, j
    assert pipeline.workflow()["state"] == "stopped" and pipeline.workflow()["by"] == "owner"
    pipeline.set_workflow("continue")


if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); n += 1
            print("ok  ", name)
    pipeline.STOPPING.set(); pipeline._kill_current()
    print(f"{n} passed (temp data: {TMP})")
