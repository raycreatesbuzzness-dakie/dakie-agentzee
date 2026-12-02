"""Tests for "a restart never fails the running stream".

Uses a temporary data folder and a fake stage that runs `sleep`, so no real dakie command or Claude call runs.
    python3 tests/test_restart_resume.py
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
import pipeline  # noqa: E402

pipeline.JOBS = TMP / "jobs.json"
pipeline.set_status = lambda *a, **k: None
pipeline.activity = lambda *a, **k: None
PROBLEMS = []
pipeline.report_problem = lambda *a, **k: PROBLEMS.append(a)
STARTED = threading.Event()


def fake_scan(j):
    p = subprocess.Popen(["sleep", "30"], start_new_session=True)
    pipeline._current["proc"] = p
    STARTED.set()
    if p.wait() != 0:
        raise RuntimeError(f"dakie scan exited {p.returncode}")
    return "top20"


pipeline.RUNNERS["scan"] = fake_scan


def new_job(jid):
    pipeline.write_json(pipeline.JOBS, [{"id": jid, "status": "running", "stage": "scan", "title": "t",
                                         "history": [], "project": ""}])


def run_worker():
    t = threading.Thread(target=pipeline.worker, daemon=True)
    t.start()
    assert STARTED.wait(5), "fake stage never started"
    return t


def test_restart_keeps_job_running():
    STARTED.clear(); PROBLEMS.clear(); pipeline.STOPPING.clear()
    new_job("r1")
    t = run_worker()
    pipeline.shutdown()                      # what the server does on restart / SIGTERM
    t.join(5)
    assert not t.is_alive(), "worker should stop after shutdown"
    j = pipeline.job("r1")
    assert j["status"] == "running" and j["stage"] == "scan", j
    assert not PROBLEMS, "a restart must not file a problem for Kodah"


def test_real_crash_still_fails():
    STARTED.clear(); PROBLEMS.clear(); pipeline.STOPPING.clear()
    new_job("c1")
    run_worker()
    pipeline._current["proc"].kill()         # the command dies on its own: a real failure
    for _ in range(50):
        if pipeline.job("c1")["status"] == "failed":
            break
        time.sleep(0.1)
    assert pipeline.job("c1")["status"] == "failed"
    assert PROBLEMS, "a real failure is still reported"
    pipeline.STOPPING.set(); pipeline._kill_current()   # stop that worker thread


def test_missing_folder_and_crash_never_kill_worker():
    """A stream whose project folder was deleted fails cleanly; an unexpected error in a stage
    (IndexError, like the Dec 3 outage) fails that stream only and the worker keeps going."""
    pipeline.STOPPING.clear(); PROBLEMS.clear()
    pipeline.RUNNERS["edit"] = lambda j: [][0]                  # the old crash: IndexError in st_edit
    pipeline.write_json(pipeline.JOBS, [
        {"id": "g1", "status": "running", "stage": "top20", "title": "gone", "history": [], "project": str(TMP / "nope")},
        {"id": "x1", "status": "running", "stage": "edit", "title": "crash", "history": [], "project": str(TMP)},
    ])
    t = threading.Thread(target=pipeline.worker, daemon=True)
    t.start()
    pipeline._wake.set()
    for _ in range(60):
        if pipeline.job("x1")["status"] == "failed":
            break
        time.sleep(0.1)
    assert pipeline.job("g1")["status"] == "failed" and "folder is gone" in pipeline.job("g1")["error"]
    assert pipeline.job("x1")["status"] == "failed", pipeline.job("x1")
    assert t.is_alive(), "worker must survive a crashing stage"
    pipeline.control("g1", "retry")                             # retry of a gone stream starts it over
    assert pipeline.job("g1")["stage"] == "queued" and pipeline.job("g1")["project"] is None
    pipeline.control("g1", "pause")
    pipeline.STOPPING.set(); pipeline._wake.set()


if __name__ == "__main__":
    n = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn(); n += 1
            print("ok  ", name)
    print(f"{n} passed (temp data: {TMP})")
