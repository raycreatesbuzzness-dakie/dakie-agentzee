"""The per-stream workflow: Lukie → Edith → Dakie → Poseo → Jannet, one stream at a time.

Mechanical steps call the `dakie` CLI (no credits). Judgment steps (top 20, edit plans, SEO copy,
reviews) run Claude Code as the matching agent. Every gate goes through approvals.py.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import threading
import time
import traceback
from pathlib import Path

import approvals
import notify
import research
import agents
from agents import ClaudeError, extract_json, is_limit, run_claude, say, set_status
from store import (DATA, HOME, PROJECTS, SKILL, _lock, activity, bump, bus, new_id, now, ph_day,
                   read_json, settings, write_json)

JOBS = DATA / "jobs.json"
LOGS = DATA / "logs"
DAKIE_BIN = str(HOME / ".local/bin/dakie")
PY = str(HOME / ".dakie_clips/venv/bin/python")
STAGES = ["queued", "init", "rights", "scan", "top20", "select", "prepare", "edit", "render", "review_clips",
          "meta", "review_meta", "publish_plan", "publish_approval", "publish", "done"]
STAGE_LABEL = {"queued": "Queued", "init": "Rights check", "rights": "Rights check", "scan": "Scanning stream",
               "top20": "Finding top 20", "select": "Dakie picks top 10", "prepare": "Downloading clips",
               "edit": "Planning edits", "render": "Rendering", "review_clips": "Dakie reviews clips",
               "meta": "Writing titles & SEO", "review_meta": "Dakie reviews copy",
               "publish_plan": "Building publish plan", "publish_approval": "Waiting to publish",
               "publish": "Publishing", "done": "Done"}
STAGE_AGENT = {"init": "edith", "rights": "edith", "scan": "edith", "top20": "edith", "select": "dakie",
               "prepare": "edith", "edit": "edith", "render": "edith", "review_clips": "dakie", "meta": "poseo",
               "review_meta": "dakie", "publish_plan": "poseo", "publish_approval": "poseo", "publish": "poseo"}
EDIT_TOOLS = ["Read", "Write", "Edit", "Glob", "Grep", "Bash(dakie:*)", "Bash(dakie *)"]

_wake = threading.Event()
_current = {"job": None, "proc": None}


# ---------------------------------------------------------------- job store
def jobs() -> list[dict]:
    return read_json(JOBS, []) or []


def job(jid: str) -> dict | None:
    return next((j for j in jobs() if j["id"] == jid), None)


def _save_job(j: dict):
    with _lock:
        all_ = jobs()
        for i, x in enumerate(all_):
            if x["id"] == j["id"]:
                all_[i] = j
                break
        else:
            all_.append(j)
        write_json(JOBS, all_)
    j = dict(j)
    j["stage_label"] = STAGE_LABEL.get(j["stage"], j["stage"])
    bus.emit("job", j)


def update(jid: str, **patch) -> dict:
    with _lock:
        j = job(jid)
        j.update(patch, updated=now())
        _save_job(j)
    return j


def add_job(url: str, meta: dict | None = None, approved: bool = True) -> dict:
    meta = meta or {}
    url = url.strip()
    if not re.match(r"https?://", url):
        raise ValueError("Paste a full link (https://...)")
    vid = meta.get("video_id") or (re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})", url) or [None, None])[1]
    for j in jobs():
        if j["url"] == url and j["status"] not in ("cancelled", "failed"):
            raise ValueError("That link is already in the queue")
    j = {"id": new_id(6), "url": url, "video_id": vid, "title": meta.get("title") or url,
         "channel": meta.get("channel", ""), "views": meta.get("views", 0), "duration": meta.get("duration", 0),
         "day": meta.get("day") or ph_day(), "stage": "queued", "status": "running" if approved else "paused",
         "created": now(), "updated": now(), "project": None, "history": [], "revisions": 0, "notes": {},
         "error": None, "clips": settings()["clips_per_stream"], "progress": ""}
    _save_job(j)
    activity("lukie", f"Queued “{j['title'][:70]}” for Edith", ref=j["id"])
    _wake.set()
    return j


def control(jid: str, action: str) -> dict:
    """Per-stream buttons. pause: finish the current step, then hold. stop: stop the current step now
    (it starts again from that step on continue). resume/continue: carry on. cancel: drop the stream."""
    j = job(jid)
    if not j:
        raise KeyError(jid)
    if action == "pause":
        j = update(jid, status="paused", paused_by="owner")
        activity("owner", f"Paused “{j['title'][:60]}”: it holds after the current step", ref=jid)
    elif action == "stop":
        j = update(jid, status="paused", paused_by="owner", progress="")
        if _current["job"] == jid:
            _halt_current()
        activity("owner", f"Stopped “{j['title'][:60]}”. Continue picks up from “{STAGE_LABEL.get(j['stage'])}”", ref=jid)
    elif action in ("resume", "continue", "start", "retry"):
        gone = j.get("project") and not Path(j["project"]).exists()
        j = update(jid, status="running", error=None, paused_by=None,
                   **({"stage": "queued", "project": None, "notes": {}, "revisions": 0} if gone else {}))
        activity("owner", f"Continued “{j['title'][:60]}”", ref=jid)
        _wake.set()
    elif action == "cancel":
        j = update(jid, status="cancelled")
        if _current["job"] == jid:
            _halt_current()
    elif action == "up":
        with _lock:
            all_ = jobs()
            i = next(k for k, x in enumerate(all_) if x["id"] == jid)
            if i > 0:
                all_[i - 1], all_[i] = all_[i], all_[i - 1]
                write_json(JOBS, all_)
    else:
        raise ValueError(f"unknown action {action}")
    return j


# ---------------------------------------------------------------- whole-workflow switch
WF = DATA / "workflow.json"
LIMIT_RETRY_S = 3600          # limit hit but no reset time given: try again after an hour


def workflow() -> dict:
    return read_json(WF, None) or {"state": "running"}


def _set_wf(w: dict):
    write_json(WF, w)
    bus.emit("workflow", w)


def set_workflow(action: str, by: str = "owner", reason: str = "", resume_at: float | None = None) -> dict:
    """pause: the current step finishes, then nothing new starts. stop: also stop the current step now
    (it runs again on continue). continue: back to work. by = owner | limit."""
    if action == "continue":
        w = {"state": "running"}
        _set_wf(w)
        activity("owner" if by == "owner" else "dakie",
                 "Workflow continued" + (" (Claude limit reset)" if by == "limit" else ""), kind="ok")
        set_status("dakie", "working", "Supervising the team")
        _wake.set()
        return w
    if action not in ("pause", "stop"):
        raise ValueError(f"unknown action {action}")
    w = {"state": "paused" if action == "pause" else "stopped", "by": by, "reason": reason,
         "since": now(), "resume_at": resume_at}
    _set_wf(w)
    if action == "stop" and _current["job"]:
        _halt_current()
    if by == "owner":
        activity("owner", "Workflow paused: the current step finishes, then the team waits" if action == "pause"
                 else "Workflow stopped: the current step was stopped and runs again on Continue", kind="warn")
    return w


def _halt_current():
    """Stop the running step on purpose (owner stop / limit): the job is not marked failed."""
    _current["halted"] = True
    _kill_current()
    if _current["job"]:
        agents.stop_run(f"job-{_current['job']}")


def _hit_limit(agent: str, j: dict, stage: str, err) -> None:
    """A usage limit stopped this step: stop the whole workflow, keep the stream where it is, tell the owner."""
    resets = getattr(err, "resets_at", None)
    auto = settings().get("limit_auto_resume", True)
    retry = resets or (time.time() + LIMIT_RETRY_S)
    w = set_workflow("stop", by="limit", reason=str(err)[:300], resume_at=retry if auto else None)
    update(j["id"], progress="", error=None)
    when = time.strftime("%I:%M %p", time.localtime(retry)).lstrip("0")
    ph = time.strftime("%I:%M %p", time.gmtime(retry + 8 * 3600)).lstrip("0")
    tail = (f"I'll continue by myself at {ph} PH" + ("" if resets else " (reset time unknown, I'll just try again)")
            if auto else "Press Continue on the Workflow page when it resets")
    msg = f"Usage limit reached at “{STAGE_LABEL.get(stage)}” of “{j['title'][:60]}”. Workflow stopped. {tail}."
    set_status(agent, "idle", "Paused: usage limit")
    set_status("dakie", "idle", "Workflow stopped: usage limit")
    activity("dakie", msg, kind="warn", ref=j["id"])
    try:
        notify.send("⏸ Agent-zee stopped: usage limit", msg + f"\n\n{str(err)[:200]}")
    except Exception:  # noqa: BLE001
        traceback.print_exc()
    print(f"limit: {msg} ({when} local)")
    return w


def _limit_resume_due() -> bool:
    w = workflow()
    return w.get("state") != "running" and w.get("by") == "limit" and bool(w.get("resume_at")) \
        and time.time() >= w["resume_at"]


STOPPING = threading.Event()   # set while the server shuts down / restarts


def shutdown():
    """Called by the server before it exits or restarts: stop the running dakie command, but leave
    the job 'running' so the interrupted stage resumes on the next start instead of failing."""
    STOPPING.set()
    _kill_current()


def _kill_current():
    p = _current.get("proc")
    if p and p.poll() is None:
        try:
            os.killpg(p.pid, signal.SIGTERM)
        except (ProcessLookupError, PermissionError):
            pass


# ---------------------------------------------------------------- helpers
def log_path(j) -> Path:
    return LOGS / f"job-{j['id']}.log"


def sh(j: dict, args: list[str], timeout: int = 6 * 3600) -> str:
    """Run a dakie CLI command (under caffeinate) and return its stdout+stderr."""
    cmd = ["caffeinate", "-i", DAKIE_BIN, *args]
    env = dict(os.environ, PATH=f"{HOME}/.local/bin:/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin")
    with open(log_path(j), "a") as lf:
        lf.write(f"\n$ dakie {' '.join(args)}\n")
        lf.flush()
        p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=env,
                             start_new_session=True)
        _current["proc"] = p
        out = []
        t0 = time.time()
        for line in p.stdout:
            lf.write(line)
            out.append(line)
            if time.time() - t0 > timeout:
                _kill_current()
        p.wait()
        _current["proc"] = None
    text = "".join(out)
    if p.returncode != 0:
        raise RuntimeError(f"dakie {args[0]} failed (exit {p.returncode}): {text.strip()[-400:]}")
    return text


def ffmpeg_bin() -> str:
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:  # noqa: BLE001
        return shutil.which("ffmpeg") or "ffmpeg"


def duration_of(path: Path) -> float:
    r = subprocess.run([ffmpeg_bin(), "-hide_banner", "-i", str(path)], capture_output=True, text=True)
    m = re.search(r"Duration: (\d+):(\d+):([\d.]+)", r.stderr)
    return int(m[1]) * 3600 + int(m[2]) * 60 + float(m[3]) if m else 0.0


def timeline_sheet(src: Path, out: Path):
    d = duration_of(src) or 36
    step = max(2.0, d / 12)
    subprocess.run([ffmpeg_bin(), "-y", "-loglevel", "error", "-i", str(src), "-vf",
                    f"fps=1/{step:.2f},scale=480:-2,tile=4x3:padding=4", "-frames:v", "1", str(out)],
                   check=False)


def qa_sheet(final: Path, out: Path):
    d = duration_of(final) or 28
    ts = [1.0, d / 2, max(1.0, d - 5)]
    args = [ffmpeg_bin(), "-y", "-loglevel", "error"]
    for t in ts:
        args += ["-ss", f"{t:.2f}", "-i", str(final)]
    fc = ";".join(f"[{i}:v]scale=360:-2[v{i}]" for i in range(3)) + ";[v0][v1][v2]hstack=3"
    subprocess.run(args + ["-filter_complex", fc, "-frames:v", "1", str(out)], check=False)


def clip_dir(proj: Path, n: int) -> Path:
    return proj / "clips" / f"clip_{n:02d}"


def ts(sec: float) -> str:
    sec = int(sec)
    return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"


def file_url(p: Path) -> str:
    return "/files/" + str(Path(p).relative_to(PROJECTS))


# ---------------------------------------------------------------- stages
def st_queued(j):
    return "init"


def st_init(j):
    set_status("edith", "working", f"Rights check: {j['channel'] or 'stream'}")
    out = subprocess.run([PY, "-c", "import sys;from dakie.fetch import init;print('PROJECT=' + str(init(sys.argv[1])))",
                          j["url"]], capture_output=True, text=True, env=dict(os.environ, PYTHONPATH=str(SKILL / "scripts")),
                         timeout=600)
    with open(log_path(j), "a") as lf:
        lf.write(out.stdout + out.stderr)
    m = re.search(r"PROJECT=(.+)", out.stdout)
    if not m:
        raise RuntimeError("dakie init failed: " + (out.stderr or out.stdout)[-400:])
    proj = Path(m[1].strip())
    info = read_json(proj / "info.json", {}) or {}
    update(j["id"], project=str(proj), title=info.get("title") or j["title"],
           channel=info.get("channel") or j["channel"], views=info.get("view_count") or j["views"],
           duration=info.get("duration") or j["duration"])
    return "rights"


def st_rights(j):
    proj = Path(j["project"])
    r = read_json(proj / "rights.json", {}) or {}
    level = r.get("level", "YELLOW")
    issues = "; ".join(r.get("issues", []))[:500]
    activity("edith", f"Rights check for “{j['title'][:60]}”: {level}" + (f" — {issues}" if issues else ""), ref=j["id"])
    if level == "RED" or (level == "YELLOW" and not settings()["allow_yellow_rights"]):
        a = approvals.request("rights", "edith", f"Rights {level}: {j['title'][:70]}",
                              (issues or "; ".join(r.get("notes", [])))[:900] +
                              "\nApprove only if you have the streamer's permission.",
                              {"level": level, "rights_md": (proj / "rights.md").read_text()[:6000] if (proj / "rights.md").exists() else ""},
                              job=j["id"])
        update(j["id"], waiting=a["id"])
        return "WAIT"
    return "scan"


def st_scan(j):
    proj = j["project"]
    set_status("edith", "working", "Scanning chat, audio and transcript")
    update(j["id"], progress="Scanning (30–90 min for a long VOD)")
    if not (Path(proj) / "analysis" / "candidates.md").exists():
        sh(j, ["scan", proj])
        sh(j, ["candidates", proj])
    return "top20"


def st_top20(j):
    proj = Path(j["project"])
    out = proj / "analysis" / "top20.json"
    if not out.exists():
        set_status("edith", "working", "Finding the 20 best moments")
        update(j["id"], progress="Edith is reading the transcript")
        prompt = (f"Project folder: {proj}\nStream: {j['title']} by {j['channel']} ({j['url']})\n\n"
                  f"Do Phase 2, steps 2–5, of {SKILL}/SKILL.md for this project. The scan and "
                  "`dakie candidates` are already done: read analysis/candidates.md in full, skim the transcript in "
                  f"~1 h chunks with `dakie text {proj} <from> <to> --compact 60`, read promising windows closely, and "
                  "pick the TOP 20 non-overlapping moments of the whole stream (10–35 s each, set by the moment; hook in the "
                  "first second, payoff before the end). v3 format: the streamer's face is half the screen, so favour "
                  "moments with a clear emotion on the face (shock, laughing, rage, hype, heartbreak) and story beats "
                  "(the game surprising them, a twist, a fail, a win, a first time) over random chaos.\n"
                  "Save analysis/top20.json as a JSON list of {rank, start, end, start_ts, end_ts, title, what_happens, "
                  "why, hook, music_risk} with start/end in seconds, rank 1 = strongest.\n"
                  "Do not prepare, render or ask questions; the Agent-zee engine handles approvals. "
                  "Finish with one line: DONE <number of moments>.")
        run_claude("edith", prompt, cwd=proj, tools=EDIT_TOOLS, log=log_path(j), add_dirs=[SKILL],
                   run_key=f"job-{j['id']}", model=settings().get("stage_models", {}).get("top20"))
    top = read_json(out, [])
    if not isinstance(top, list) or len(top) < j["clips"]:
        raise RuntimeError(f"top20.json has {len(top) if isinstance(top, list) else 0} moments; need at least {j['clips']}")
    top = sorted(top, key=lambda m: m.get("rank", 99))
    activity("edith", f"Found the top {len(top)} moments in “{j['title'][:60]}”", ref=j["id"])
    a = approvals.request("top10", "edith", f"Top {len(top)} moments: {j['title'][:60]}",
                          f"Pick {j['clips']} of {len(top)} moments from {j['channel']}'s stream.",
                          {"moments": top, "pick": j["clips"], "project": proj.name}, job=j["id"])
    update(j["id"], waiting=a["id"], progress="")
    return "WAIT"


def st_prepare(j):
    proj = Path(j["project"])
    sel = read_json(proj / "analysis" / "selected.json", [])
    for i, m in enumerate(sel, 1):
        if j_cancelled(j):
            return "STOP"
        d = clip_dir(proj, i)
        if not (d / "prep.json").exists():
            set_status("edith", "working", f"Downloading clip {i}/{len(sel)}")
            update(j["id"], progress=f"Preparing clip {i}/{len(sel)}")
            sh(j, ["prepare", str(proj), str(i), str(m["start"]), str(m["end"])])
        if (d / "source.mp4").exists() and not (d / "timeline.jpg").exists():
            timeline_sheet(d / "source.mp4", d / "timeline.jpg")
    return "edit"


def st_edit(j):
    proj = Path(j["project"])
    sel = read_json(proj / "analysis" / "selected.json", [])
    notes = j.get("notes", {}).get("clips") or {}
    todo = [int(n) for n in notes] if notes else [i for i in range(1, len(sel) + 1)
                                                   if not (clip_dir(proj, i) / "plan.json").exists()]
    if todo:
        set_status("edith", "working", "Writing edit plans" if not notes else "Applying Dakie's notes")
        update(j["id"], progress=f"Edith is planning {len(todo)} clip(s)")
        lines = "\n".join(f"- clip {i}: {sel[i - 1].get('title', '')} ({ts(sel[i - 1]['start'])}–{ts(sel[i - 1]['end'])})"
                          for i in todo)
        rev = ""
        if notes:
            rev = "\n\nDAKIE'S REVISION NOTES (fix exactly these, then save the plan/facecam changes):\n" + \
                  "\n".join(f"- clip {k}: {v}" for k, v in notes.items())
        prompt = (f"Project folder: {proj}\nClips to plan:\n{lines}\n\n"
                  f"Do Phase 3, steps 2–4, of {SKILL}/SKILL.md for these clips: look at "
                  "clips/clip_NN/timeline.jpg (frames across source.mp4) and prep.json, fix facecam.json when the box "
                  "doesn't cover the whole webcam overlay (or set mode fullcam/none), run `dakie layout` when a cam_off is "
                  "needed, read `dakie words`, and write clips/clip_NN/plan.json following references/editing.md. Run "
                  "`dakie sfx list` once and vary the sound effects across clips. Do NOT render and do not ask questions."
                  f"{rev}\nFinish with one line: DONE.")
        run_claude("edith", prompt, cwd=proj, tools=EDIT_TOOLS, log=log_path(j), add_dirs=[SKILL],
                   run_key=f"job-{j['id']}")
        for i in todo:                                            # force a fresh render for edited clips
            f = clip_dir(proj, i) / "final.mp4"
            if f.exists() and notes:
                f.unlink()
    missing = [i for i in range(1, len(sel) + 1) if not (clip_dir(proj, i) / "plan.json").exists()]
    if missing:
        raise RuntimeError(f"No plan.json for clip(s) {missing}")
    return "render"


def st_render(j):
    proj = Path(j["project"])
    n = len(read_json(proj / "analysis" / "selected.json", []))
    for i in range(1, n + 1):
        if j_cancelled(j):
            return "STOP"
        d = clip_dir(proj, i)
        fin = d / "final.mp4"
        if not fin.exists() or fin.stat().st_mtime < (d / "plan.json").stat().st_mtime:
            set_status("edith", "working", f"Rendering clip {i}/{n}")
            update(j["id"], progress=f"Rendering clip {i}/{n}")
            sh(j, ["render", str(proj), str(i)])
            bump("clips_edited")
        qa_sheet(fin, d / "qa.jpg")
    clips = []
    for i in range(1, n + 1):
        d = clip_dir(proj, i)
        plan = read_json(d / "plan.json", {}) or {}
        clips.append({"n": i, "video": file_url(d / "final.mp4"), "qa": file_url(d / "qa.jpg"),
                      "title": plan.get("title") or plan.get("hook") or "", "duration": round(duration_of(d / "final.mp4"), 1),
                      "press": (read_json(d / "render.json", {}) or {}).get("press_file", "")})
    activity("edith", f"Finished editing {n} clips for “{j['title'][:50]}”", ref=j["id"])
    a = approvals.request("final_clips", "edith", f"{n} finished clips: {j['title'][:60]}",
                          f"Review the {n} edited clips (layout, punch words, punchline, crop).",
                          {"clips": clips, "project": proj.name}, job=j["id"])
    update(j["id"], waiting=a["id"], progress="")
    return "WAIT"


def _clip_digest(proj: Path, todo: list[int]) -> str:
    """What Poseo needs per clip, read here for free instead of by Claude (no images, no extra file reads)."""
    sel = read_json(proj / "analysis" / "selected.json", []) or []
    out = []
    for n in todo:
        d = clip_dir(proj, n)
        s = sel[n - 1] if n <= len(sel) else {}
        plan = read_json(d / "plan.json", {}) or {}
        hook = plan.get("hook")
        hook = hook.get("text") if isinstance(hook, dict) else hook
        said = ""
        srt = d / "captions.srt"
        if srt.exists():
            said = " ".join(l.strip() for l in srt.read_text(errors="ignore").splitlines()
                            if l.strip() and not l.strip().isdigit() and "-->" not in l)
        out.append(f"clip {n} ({ts(s.get('start', 0))}–{ts(s.get('end', 0))}, {plan.get('duration') or ''}s)\n"
                   f"  moment: {s.get('title', '')}\n  what happens: {str(s.get('what_happens', ''))[:300]}\n"
                   f"  why it's good: {str(s.get('why', ''))[:200]}\n  on-screen hook: {hook or s.get('hook', '')}\n"
                   f"  said: {said[:500]}")
    return "\n".join(out)


def st_meta(j):
    proj = Path(j["project"])
    n = len(read_json(proj / "analysis" / "selected.json", []))
    notes = j.get("notes", {}).get("meta") or {}
    todo = [int(k) for k in notes] if notes else [i for i in range(1, n + 1)
                                                   if not (proj / "final" / f"clip_{i:02d}" / "metadata.json").exists()]
    if todo:
        set_status("poseo", "working", "Writing titles, captions and hashtags")
        update(j["id"], progress=f"Poseo is writing copy for {len(todo)} clip(s)")
        rev = ""
        if notes:
            rev = "\n\nDAKIE'S REVISION NOTES:\n" + "\n".join(f"- clip {k}: {v}" for k, v in notes.items())
        prompt = (f"Project folder: {proj}\nStream: {j['title']} by {j['channel']}\n"
                  f"Clips: {', '.join(map(str, todo))}\n\n"
                  f"Do Phase 4, steps 1–2, of {SKILL}/SKILL.md for these clips: write clips/clip_NN/meta.json in the "
                  "house style of references/seo.md, then package them and fix the metadata warnings.\n\n"
                  "WORK IN ONE PASS (saves Claude usage):\n"
                  "- Everything you need about each clip is in the CLIP DIGEST below. Do NOT open images "
                  "(timeline.jpg, qa.jpg, cover.jpg), plan.json, selected.json, top20.json or `dakie words`.\n"
                  "- Read references/seo.md once. Skip the rest of SKILL.md beyond Phase 4.\n"
                  "- Run `dakie keywords` once, with several phrases in the same call.\n"
                  "- Write all meta.json files, then package all of them in ONE Bash call: "
                  f"`for n in {' '.join(map(str, todo))}; do dakie package {proj} $n; done`.\n"
                  "- Fix only the clips that print 🟡/🔴 warnings and re-package just those. At most 2 fix rounds.\n"
                  "Hashtags must be specific to each clip and unique across clips. Use the latest insights in your "
                  f"brain. Do not publish or ask questions.{rev}\n\nCLIP DIGEST\n{_clip_digest(proj, todo)}\n\n"
                  "Finish with one line: DONE.")
        run_claude("poseo", prompt, cwd=proj, tools=EDIT_TOOLS, log=log_path(j), add_dirs=[SKILL],
                   run_key=f"job-{j['id']}")
    items = []
    for i in range(1, n + 1):
        m = read_json(proj / "final" / f"clip_{i:02d}" / "metadata.json", None)
        if not m:
            raise RuntimeError(f"clip {i} was not packaged (no final/clip_{i:02d}/metadata.json)")
        cc = proj / "final" / f"clip_{i:02d}" / "copyright_check.md"
        flags = [ln.strip() for ln in cc.read_text().splitlines() if "🔴" in ln][:3] if cc.exists() else []
        items.append({"n": i, "meta": m, "red": flags})
    activity("poseo", f"Wrote titles, captions and hashtags for {n} clips", ref=j["id"])
    a = approvals.request("publish_meta", "poseo", f"Publishing copy for {n} clips: {j['title'][:50]}",
                          "Titles, descriptions, captions, hashtags and SEO for every platform.",
                          {"items": items, "project": proj.name}, job=j["id"])
    update(j["id"], waiting=a["id"], progress="")
    return "WAIT"


def st_publish_plan(j):
    proj = Path(j["project"])
    set_status("poseo", "working", "Building the publish plan")
    out = sh(j, ["publish", "plan", str(proj)])
    plan = read_json(proj / "final" / "publish_plan.json", {}) or {}
    if not plan.get("items"):
        activity("poseo", "Nothing to publish (no platform connected or everything already posted).", ref=j["id"])
        return "done"
    md = (proj / "final" / "publish_plan.md").read_text() if (proj / "final" / "publish_plan.md").exists() else out
    plats = sorted({i["platform"] for i in plan["items"]})
    tiktok = "tiktok" in plats
    summary = f"{len(plan['items'])} uploads to {', '.join(plats)}. Plan ID {plan['plan_id']}."
    if tiktok:
        summary += "\nTikTok: switch your account to PRIVATE before approving (posts land as 'Only me' until TikTok approves the app)."
    a = approvals.request("publish_run", "poseo", f"Publish {len(plan['items'])} uploads: {j['title'][:50]}", summary,
                          {"plan_id": plan["plan_id"], "markdown": md[:30000], "platforms": plats,
                           "count": len(plan["items"]), "project": proj.name}, job=j["id"])
    update(j["id"], waiting=a["id"], plan_id=plan["plan_id"])
    return "WAIT"


def st_publish(j):
    proj = Path(j["project"])
    set_status("poseo", "working", "Uploading clips")
    update(j["id"], progress="Uploading")
    log_f = proj / "final" / "publish_log.json"
    before = len(read_json(log_f, []) or [])
    try:
        sh(j, ["publish", "run", str(proj), "--approve", j["plan_id"]])
    except RuntimeError as e:
        activity("poseo", f"Publish run stopped: {str(e)[:200]}", kind="error", ref=j["id"])
    log = (read_json(log_f, []) or [])[before:]
    ok = [e for e in log if e.get("ok")]
    bad = [e for e in log if not e.get("ok")]
    bump("posts_live", len(ok))
    by = {}
    for e in ok:
        by[e["platform"]] = by.get(e["platform"], 0) + 1
    activity("poseo", f"Published {len(ok)} uploads (" + ", ".join(f"{k} {v}" for k, v in by.items()) + ")"
             + (f" · {len(bad)} failed" if bad else ""), kind="published", ref=j["id"])
    if bad:
        reasons = "; ".join(f"clip {e['clip']} {e['platform']}: {e.get('error', '')[:80]}" for e in bad[:5])
        notify.send("Some uploads failed", reasons)
        if any(e["platform"] == "instagram" for e in bad):
            activity("poseo", "Instagram refused the uploads again: post those Reels manually from final/ (captions are in metadata.md).",
                     kind="info", ref=j["id"])
    if by.get("tiktok"):
        notify.send("TikTok posts are 'Only me'", "Switch your TikTok account back to public, then set each new post to Everyone.")
    update(j["id"], published=len(ok), failed=len(bad), progress="")
    return "done"


def j_cancelled(j) -> bool:
    x = job(j["id"])
    return not x or x["status"] in ("cancelled", "paused")


RUNNERS = {"queued": st_queued, "init": st_init, "rights": st_rights, "scan": st_scan, "top20": st_top20,
           "prepare": st_prepare, "edit": st_edit, "render": st_render, "meta": st_meta,
           "publish_plan": st_publish_plan, "publish": st_publish}


# ---------------------------------------------------------------- approval handlers
def _job_of(a):
    return job(a["job"]) if a.get("job") else None


def on_rights(a):
    j = _job_of(a)
    if a["status"] == "approved":
        update(j["id"], stage="scan", status="running", waiting=None)
    else:
        update(j["id"], status="cancelled", waiting=None, error="Rights not approved")
    _wake.set()


def on_top10(a):
    j = _job_of(a)
    if a["status"] != "approved":
        update(j["id"], status="paused", waiting=None, error="Top 10 rejected: " + (a.get("note") or ""))
        return
    proj = Path(j["project"])
    top = a["payload"]["moments"]
    ranks = (a.get("result") or {}).get("selected") or [m["rank"] for m in top[:j["clips"]]]
    adjust = (a.get("result") or {}).get("adjust") or {}
    by_rank = {m["rank"]: m for m in top}
    sel = []
    for r in ranks:
        m = dict(by_rank[int(r)])
        if str(r) in adjust:
            m.update({k: float(v) for k, v in adjust[str(r)].items() if k in ("start", "end")})
        sel.append(m)
    write_json(proj / "analysis" / "selected.json", sel)
    update(j["id"], stage="prepare", status="running", waiting=None)
    _wake.set()


def on_final_clips(a):
    j = _job_of(a)
    res = a.get("result") or {}
    if a["status"] == "approved":
        notes = j.get("notes", {})
        notes.pop("clips", None)
        update(j["id"], stage="meta", status="running", waiting=None, notes=notes)
    elif a["status"] == "revise":
        notes = j.get("notes", {})
        notes["clips"] = res.get("revise") or {str(c["n"]): a.get("note") for c in a["payload"]["clips"]}
        update(j["id"], stage="edit", status="running", waiting=None, notes=notes, revisions=j["revisions"] + 1)
    else:
        update(j["id"], status="paused", waiting=None, error="Clips rejected: " + (a.get("note") or ""))
    _wake.set()


def on_publish_meta(a):
    j = _job_of(a)
    res = a.get("result") or {}
    notes = j.get("notes", {})
    if a["status"] == "approved":
        notes.pop("meta", None)
        update(j["id"], stage="publish_plan", status="running", waiting=None, notes=notes)
    elif a["status"] == "revise":
        notes["meta"] = res.get("revise") or {str(i["n"]): a.get("note") for i in a["payload"]["items"]}
        update(j["id"], stage="meta", status="running", waiting=None, notes=notes)
    else:
        update(j["id"], status="paused", waiting=None, error="Copy rejected: " + (a.get("note") or ""))
    _wake.set()


def on_publish_run(a):
    j = _job_of(a)
    if a["status"] == "approved":
        update(j["id"], stage="publish", status="running", waiting=None)
    else:
        update(j["id"], stage="done", status="done", waiting=None, note="Not published (rejected)")
        activity("poseo", "OK, I won't publish this batch. The finished clips stay in final/.", ref=j["id"])
    _wake.set()


approvals.HANDLERS.update(rights=on_rights, top10=on_top10, final_clips=on_final_clips,
                          publish_meta=on_publish_meta, publish_run=on_publish_run)


# ---------------------------------------------------------------- Dakie's reviews
def _dakie_log():
    return LOGS / f"dakie-{ph_day()}.log"


def review_top10(a):
    p = a["payload"]
    compact = [{k: m.get(k) for k in ("rank", "start_ts", "end_ts", "title", "what_happens", "why", "hook", "music_risk")}
               for m in p["moments"]]
    prompt = ("Edith found these moments in one GTA 6 stream:\n" + json.dumps(compact, ensure_ascii=False) +
              f"\n\nPick exactly {p['pick']} for our Shorts: funniest, most entertaining, most engaging, highest viral "
              "potential. Avoid high music risk, spoilers, menus and moments that need context. Reply ONLY with JSON: "
              '{"selected": [ranks in your order, best first], "note": "one friendly sentence to Edith"}')
    r = run_claude("dakie", prompt, cwd=DATA, tools=[], log=_dakie_log())
    d = extract_json(r["text"])
    if isinstance(d, list):
        d = {"selected": d}
    ranks = [int(x) for x in d.get("selected", [])]
    valid = {m["rank"] for m in p["moments"]}
    ranks = [x for x in dict.fromkeys(ranks) if x in valid][:p["pick"]]
    if len(ranks) < p["pick"]:
        for m in p["moments"]:
            if m["rank"] not in ranks and len(ranks) < p["pick"]:
                ranks.append(m["rank"])
    return {"decision": "approved", "note": d.get("note", ""), "data": {"selected": ranks}}


def review_clips(a):
    j = _job_of(a)
    proj = Path(j["project"])
    p = a["payload"]
    sheets = "\n".join(f"- clip {c['n']} ({c['duration']} s): {clip_dir(proj, c['n']) / 'qa.jpg'}  title: {c['title']}"
                       for c in p["clips"])
    final_round = j["revisions"] >= settings()["max_revisions"]
    prompt = (f"Review Edith's finished clips. Each QA sheet shows 3 frames (≈1 s, middle, end−5 s) of a vertical clip (webcam top, gameplay bottom):\n"
              f"{sheets}\n\nRead every image. Send a clip back only for a clear defect: the top panel shows game UI or an "
              "empty room instead of the streamer, the punch words or punchline are cut off, unreadable or cover the face, "
              "the ending punchline is missing, the gameplay crop cuts the action, black/frozen frames, or duration outside 10–35 s."
              + (" This is the final round: approve unless a clip is unusable." if final_round else "") +
              '\nReply ONLY with JSON: {"revise": {"<clip number>": "<one concrete fix>"}, "note": "one sentence to Edith"} '
              "(empty revise object when all are fine).")
    r = run_claude("dakie", prompt, cwd=proj, tools=["Read"], log=_dakie_log())
    d = extract_json(r["text"])
    rev = {str(k): v for k, v in (d.get("revise") or {}).items() if v}
    if rev and not final_round:
        return {"decision": "revise", "note": d.get("note", ""), "data": {"revise": rev}}
    return {"decision": "approved", "note": d.get("note", "") + (f" (kept despite notes: {rev})" if rev else "")}


def review_meta(a):
    items = a["payload"]["items"]
    red = [i["n"] for i in items if i["red"]]
    compact = [{"clip": i["n"], "youtube_title": (i["meta"].get("youtube") or {}).get("title"),
                "tiktok": (i["meta"].get("tiktok") or {}).get("caption", "")[:300],
                "hashtags": i["meta"].get("hashtags")} for i in items]
    j = _job_of(a)
    final_round = j.get("meta_rounds", 0) >= settings()["max_revisions"]
    prompt = ("Review Poseo's publishing copy for these GTA 6 Shorts:\n" + json.dumps(compact, ensure_ascii=False) +
              "\n\nCheck: title ≤ 70 chars in the house style and clickable, hashtags specific to each clip and not "
              "repeated as a set, streamer credited, nothing misleading or offensive. Reply ONLY with JSON: "
              '{"revise": {"<clip>": "<one concrete fix>"}, "note": "one sentence to Poseo"}')
    r = run_claude("dakie", prompt, cwd=DATA, tools=[], log=_dakie_log())
    d = extract_json(r["text"])
    rev = {str(k): v for k, v in (d.get("revise") or {}).items() if v}
    for n in red:
        rev.setdefault(str(n), "Fix the 🔴 item in copyright_check.md")
    if rev and not final_round:
        update(j["id"], meta_rounds=j.get("meta_rounds", 0) + 1)
        return {"decision": "revise", "note": d.get("note", ""), "data": {"revise": rev}}
    return {"decision": "approved", "note": d.get("note", "")}


def review_publish(a):
    md = a["payload"].get("markdown", "")
    if "🔴" in md:
        raise RuntimeError("the plan has 🔴 copyright items")
    return {"decision": "approved", "note": "Plan checked: no 🔴 items."}


def review_research(a):
    picks = a["payload"]["picks"]
    if not picks:
        return {"decision": "rejected", "note": "No usable streams today."}
    return {"decision": "approved", "note": f"{len(picks)} streams look good, Lukie. Send them to Edith.",
            "data": {"selected": [p["url"] for p in picks]}}


approvals.REVIEWERS.update(top10=review_top10, final_clips=review_clips, publish_meta=review_meta,
                           publish_run=review_publish, research_plan=review_research)


# ---------------------------------------------------------------- Lukie: daily research
def run_research(trigger: str = "manual") -> dict:
    set_status("lukie", "working", "Searching for viral GTA 6 streams")
    activity("lukie", "Started today's stream research" + (" (scheduled)" if trigger == "schedule" else ""))
    try:
        plan = research.find_streams(log=lambda m: activity("lukie", m, kind="error"))
    except Exception as e:  # noqa: BLE001
        set_status("lukie", "error", "Research failed")
        activity("lukie", f"Research failed: {e}", kind="error")
        raise
    research.save_plan(plan)
    research.log_found(plan)
    lines = "\n".join(f"{i}. {p['channel']} — {p['title'][:60]} ({p['views'] / 1e6:.1f}M views, {p['duration'] // 3600}h{p['duration'] % 3600 // 60:02d})"
                      for i, p in enumerate(plan["picks"], 1))
    a = approvals.request("research_plan", "lukie", f"Stream plan for {plan['day']} ({len(plan['picks'])} links)",
                          lines or "No streams matched the filters.", {"picks": plan["picks"], "day": plan["day"]})
    return a


def on_research(a):
    if a["status"] != "approved":
        set_status("lukie", "idle", "Plan not approved")
        return
    chosen = set((a.get("result") or {}).get("selected") or [p["url"] for p in a["payload"]["picks"]])
    n = 0
    for p in a["payload"]["picks"]:
        if p["url"] in chosen:
            try:
                add_job(p["url"], {**p, "day": a["payload"]["day"]}, approved=settings()["auto_start_jobs"])
                n += 1
            except ValueError:
                pass
    say("lukie", f"Sent {n} links to Edith!", to="edith")
    set_status("lukie", "idle", "Plan sent to Edith")


approvals.HANDLERS["research_plan"] = on_research


# ---------------------------------------------------------------- Jannet: cleanup
KEEP = {"final", "info.json", "rights.json", "rights.md"}


def _size(p: Path) -> int:
    if p.is_file():
        return p.stat().st_size
    return sum(f.stat().st_size for f in p.rglob("*") if f.is_file())


def published_complete(proj: Path) -> tuple[bool, str]:
    final = proj / "final"
    clips = sorted(final.glob("clip_*")) if final.exists() else []
    if not clips:
        return False, "no final clips"
    log = read_json(final / "publish_log.json", []) or []
    done = {(e["clip"], e["platform"]) for e in log if e.get("ok")}
    plats = {e["platform"] for e in log if e.get("ok")} - {"instagram"}
    if not plats:
        return False, "nothing published yet"
    missing = [f"clip {int(c.name[5:])} {p}" for c in clips for p in plats if (int(c.name[5:]), p) not in done]
    return (not missing), ("all clips published on " + ", ".join(sorted(plats))) if not missing else \
        ("missing: " + ", ".join(missing[:6]))


def edith_progress() -> dict:
    """Edith's page: per-project clip counts read straight from the project folders.
    Stages: downloaded (clips/clip_NN/source.mp4) → planned (plan.json) → edited (final.mp4)
    → packaged (final/clip_NN/*.mp4) → published (publish_log.json)."""
    today = ph_day()
    by_proj = {}
    for j in jobs():
        if j.get("project"):
            by_proj.setdefault(j["project"], j)                    # first (oldest) job per project
            if j["status"] in ("running", "waiting", "paused") and j["stage"] != "done":
                by_proj[j["project"]] = j                          # an active job wins
    tot = {"downloaded": 0, "planned": 0, "edited": 0, "packaged": 0, "published": 0,
           "downloaded_today": 0, "edited_today": 0}
    projects = []
    for proj in sorted((p for p in PROJECTS.iterdir() if p.is_dir() and (p / "info.json").exists()), reverse=True):
        info = read_json(proj / "info.json", {}) or {}
        sel = read_json(proj / "analysis" / "selected.json", []) or []
        log = read_json(proj / "final" / "publish_log.json", []) or []
        pub = {e.get("clip") for e in log if e.get("ok")}
        nums = {int(d.name[5:]) for d in (proj / "clips").glob("clip_*") if d.name[5:].isdigit()} | \
               {int(d.name[5:]) for d in (proj / "final").glob("clip_*") if d.name[5:].isdigit()}
        clips = []
        for n in sorted(nums):
            d, fd = clip_dir(proj, n), proj / "final" / f"clip_{n:02d}"
            src, fin = d / "source.mp4", d / "final.mp4"
            pkg = sorted(fd.glob("*.mp4")) if fd.exists() else []
            c = {"n": n, "downloaded": src.exists() or bool(pkg), "planned": (d / "plan.json").exists() or bool(pkg),
                 "edited": fin.exists() or bool(pkg), "packaged": bool(pkg), "published": n in pub,
                 "title": (read_json(d / "plan.json", {}) or {}).get("title") or (sel[n - 1].get("title") if n <= len(sel) else "")}
            c["thumb"] = file_url(fd / "cover.jpg") if (fd / "cover.jpg").exists() else \
                file_url(d / "qa.jpg") if (d / "qa.jpg").exists() else ""
            c["video"] = file_url(pkg[0]) if pkg else file_url(fin) if fin.exists() else ""
            for k in ("downloaded", "planned", "edited", "packaged", "published"):
                tot[k] += c[k]
            if src.exists() and ph_day(src.stat().st_mtime) == today:
                tot["downloaded_today"] += 1
            if fin.exists() and ph_day(fin.stat().st_mtime) == today:
                tot["edited_today"] += 1
            clips.append(c)
        j = by_proj.get(str(proj)) or {}
        projects.append({"name": proj.name, "title": info.get("title") or proj.name, "channel": info.get("channel"),
                         "target": max(len(sel), len(clips)), "clips": clips,
                         "scanned": (proj / "analysis" / "candidates.json").exists(),
                         "top20": (proj / "analysis" / "top20.json").exists(),
                         "job": {"id": j.get("id"), "stage": j.get("stage_label") or j.get("stage"),
                                 "status": j.get("status"), "progress": j.get("progress")} if j else None})
    return {"day": today, "totals": tot, "projects": projects}


POSEO_STAGES = ("meta", "review_meta", "publish_plan", "publish_approval", "publish")
PLAT_ORDER = ("youtube", "facebook", "instagram", "tiktok")


def poseo_progress() -> dict:
    """Poseo's page: publishing copy, the current publish plan and each upload's result, per project.
    Reads final/clip_NN/metadata.json, final/publish_plan.json and final/publish_log.json."""
    today = ph_day()
    by_proj = {}
    for j in jobs():
        if j.get("project"):
            by_proj.setdefault(j["project"], j)
            if j["status"] in ("running", "waiting", "paused") and j["stage"] != "done":
                by_proj[j["project"]] = j
    tot = {"posted_today": 0, "failed_today": 0, "queued": 0, "posted": 0, "by_platform": {}}
    projects = []
    for proj in sorted((p for p in PROJECTS.iterdir() if p.is_dir() and (p / "info.json").exists()), reverse=True):
        final = proj / "final"
        clips = sorted(int(d.name[5:]) for d in final.glob("clip_*") if d.name[5:].isdigit()) if final.exists() else []
        if not clips:
            continue
        info = read_json(proj / "info.json", {}) or {}
        plan = read_json(final / "publish_plan.json", {}) or {}
        log = read_json(final / "publish_log.json", []) or []
        j = by_proj.get(str(proj)) or {}
        active = j.get("status") in ("running", "waiting", "paused") and j.get("stage") != "done"
        uploading = active and j.get("stage") == "publish" and j.get("status") == "running"
        last = {}                                           # newest result per (clip, platform)
        for e in log:
            k = (e.get("clip"), e.get("platform"))
            if e.get("ok") or not (last.get(k) or {}).get("ok"):
                last[k] = e
            if ph_day(e.get("time", 0)) == today:
                tot["posted_today" if e.get("ok") else "failed_today"] += 1
            if e.get("ok"):
                tot["posted"] += 1
                tot["by_platform"][e["platform"]] = tot["by_platform"].get(e["platform"], 0) + 1
        items, first_open = [], True
        for i in plan.get("items", []):
            e = last.get((i["clip"], i["platform"]))
            if e and e.get("ok"):
                st = "posted"
            elif e and e.get("plan") == plan.get("plan_id") and not e.get("ok"):
                st = "failed"
            elif uploading and first_open:
                st, first_open = "uploading", False
            else:
                st = "queued"
                tot["queued"] += 1
            items.append({"clip": i["clip"], "platform": i["platform"], "state": st,
                          "title": i.get("title") or (i.get("caption") or "").split("\n")[0][:90],
                          "url": (e or {}).get("url") if st == "posted" else "",
                          "error": (e or {}).get("error", "") if st == "failed" else "",
                          "content": {"title": i.get("title", ""), "text": i.get("description") or i.get("caption") or "",
                                      "tags": i.get("tags") or [], "privacy": i.get("privacy", ""),
                                      "flags": i.get("flags") or []}})
        contents = {}                                       # clip -> what will be posted (plan first, else metadata.json)
        for n in clips:
            md = read_json(final / f"clip_{n:02d}" / "metadata.json", {}) or {}
            posts = {it["platform"]: it["content"] for it in items if it["clip"] == n}
            if not posts:
                for p in PLAT_ORDER:
                    m = md.get(p)
                    if isinstance(m, dict):
                        posts[p] = {"title": m.get("title", ""), "text": m.get("description") or m.get("caption") or "",
                                    "tags": m.get("tags") or [], "privacy": "", "flags": [],
                                    "hashtags": m.get("hashtags") or md.get("hashtags") or []}
            if posts:
                contents[str(n)] = {"posts": {p: posts[p] for p in PLAT_ORDER if p in posts},
                                    "seo": md.get("seo") or {}, "from_plan": any(it["clip"] == n for it in items)}
        cells = {f"{c}:{p}": {"state": "posted", "url": e.get("url", ""), "note": e.get("note", "")}
                 for (c, p), e in last.items() if e.get("ok")}
        for e in last.values():
            if not e.get("ok"):
                cells.setdefault(f"{e['clip']}:{e['platform']}", {"state": "failed", "error": e.get("error", "")[:300]})
        for it in items:                                    # the current plan wins for open items
            if it["state"] != "posted":
                cells[f"{it['clip']}:{it['platform']}"] = {"state": it["state"], "error": it["error"]}
        plats = [p for p in PLAT_ORDER if any(k.endswith(":" + p) for k in cells)] or \
                [p for p in PLAT_ORDER if p in {i["platform"] for i in plan.get("items", [])}]
        created = plan.get("created", 0)
        if not plan:
            pstate = "none"
        elif active and j.get("stage") == "publish_approval" or (j.get("waiting") and j.get("stage") == "publish_plan"):
            pstate = "waiting"
        elif uploading:
            pstate = "uploading"
        elif items and all(i["state"] == "posted" for i in items):
            pstate = "done"
        elif time.time() - created > 24 * 3600:
            pstate = "expired"
        else:
            pstate = "ready"
        projects.append({
            "name": proj.name, "title": info.get("title") or proj.name, "channel": info.get("channel"),
            "clips": clips, "platforms": plats, "cells": cells, "contents": contents,
            "copy": sum((final / f"clip_{n:02d}" / "metadata.json").exists() for n in clips),
            "plan": {"id": plan.get("plan_id"), "created": created, "state": pstate, "items": items,
                     "skipped": plan.get("skipped", []), "not_connected": plan.get("not_connected", [])} if plan else None,
            "job": {"id": j.get("id"), "stage": j.get("stage"), "label": j.get("stage_label") or j.get("stage"),
                    "status": j.get("status"), "progress": j.get("progress"), "waiting": j.get("waiting"),
                    "poseo": j.get("stage") in POSEO_STAGES} if active else None})
    return {"day": today, "totals": tot, "projects": projects}


def cleanup_candidates() -> list[dict]:
    out = []
    for proj in sorted(PROJECTS.iterdir()):
        if not proj.is_dir():
            continue
        extra = [p for p in proj.iterdir() if p.name not in KEEP and not p.name.startswith(".")]
        if not extra:
            continue
        ok, why = published_complete(proj)
        busy = any(j.get("project") == str(proj) and j["status"] in ("running", "paused") and j["stage"] != "done"
                   for j in jobs())
        out.append({"project": proj.name, "paths": [p.name for p in extra], "bytes": sum(_size(p) for p in extra),
                    "published": ok and not busy, "why": "a job is still running" if busy else why})
    return out


def run_cleanup(trigger: str = "manual"):
    set_status("jannet", "working", "Checking local storage")
    cands = [c for c in cleanup_candidates() if c["published"]]
    if not cands:
        activity("jannet", "Storage is tidy: no published projects with leftover working files.")
        set_status("jannet", "idle", "All tidy")
        return None
    gb = sum(c["bytes"] for c in cands) / 1e9
    lines = "\n".join(f"- {c['project']}: {c['bytes'] / 1e9:.1f} GB ({', '.join(c['paths'][:5])})" for c in cands)
    return approvals.request("cleanup", "jannet", f"Move {gb:.1f} GB of working files to the Trash",
                             lines + "\nFinals (final/), info.json and rights files stay.", {"projects": cands})


def review_cleanup(a):
    bad = []
    for c in a["payload"]["projects"]:
        ok, why = published_complete(PROJECTS / c["project"])
        if not ok:
            bad.append(f"{c['project']}: {why}")
    if bad:
        return {"decision": "rejected", "note": "Not everything is published yet: " + "; ".join(bad)[:300]}
    return {"decision": "approved", "note": "Checked the publish logs: all published. Go ahead, Jannet."}


def on_cleanup(a):
    if a["status"] != "approved":
        set_status("jannet", "idle", "Cleanup not approved")
        return
    freed = 0
    trash = Path.home() / ".Trash"
    for c in a["payload"]["projects"]:
        proj = PROJECTS / c["project"]
        dest = trash / f"{c['project']} (working files {time.strftime('%H%M%S')})"
        dest.mkdir(parents=True, exist_ok=True)
        for name in c["paths"]:
            src = proj / name
            if src.exists() and name not in KEEP:
                freed += _size(src)
                shutil.move(str(src), str(dest / name))
    bump("storage_freed_gb", round(freed / 1e9, 2))
    activity("jannet", f"Moved {freed / 1e9:.1f} GB of published projects' working files to the Trash ✨", kind="published")
    say("jannet", f"Freed {freed / 1e9:.1f} GB!")
    set_status("jannet", "idle", "Sparkling clean")


approvals.REVIEWERS["cleanup"] = review_cleanup
approvals.HANDLERS["cleanup"] = on_cleanup


# ---------------------------------------------------------------- worker (one stream at a time)
def _next_job():
    if workflow().get("state") != "running":
        return None
    for j in jobs():
        if j["status"] == "running" and j["stage"] in RUNNERS:
            return j
    return None


def worker():
    # resume: a job that was mid-stage when the server stopped simply re-runs that stage (each stage is idempotent)
    while True:
        if _limit_resume_due():
            set_workflow("continue", by="limit")
        j = _next_job()
        if not j:
            for a in ("edith", "poseo"):
                from agents import LIVE
                if LIVE.get(a, {}).get("status") == "working":
                    set_status(a, "idle", "Waiting for the next stream")
            _wake.wait(30)
            _wake.clear()
            continue
        stage = j["stage"]
        if j.get("project") and stage not in ("queued", "init") and not Path(j["project"]).exists():
            update(j["id"], status="failed", progress="",
                   error="Project folder is gone (deleted or cleaned up). Retry starts this stream over.")
            activity("edith", f"Skipped “{j['title'][:60]}”: its project folder is gone", kind="warn", ref=j["id"])
            continue
        _current["job"] = j["id"]
        _current["halted"] = False
        agent = STAGE_AGENT.get(stage, "edith")
        try:
            nxt = RUNNERS[stage](j)
            if nxt == "STOP":
                continue
            if nxt == "WAIT":
                update(j["id"], status="waiting")
            else:
                x = job(j["id"])
                if x["status"] in ("running", "paused"):     # paused mid-step: keep the finished step, stay paused
                    keep = x["status"] == "paused" and nxt != "done"
                    update(j["id"], stage=nxt, status="paused" if keep else "done" if nxt == "done" else "running",
                           history=x["history"] + [{"stage": stage, "t": now()}])
                    if nxt == "done":
                        activity("dakie", f"Stream finished: “{x['title'][:60]}” 🎉", kind="published", ref=j["id"])
                        bump("streams_done")
        except Exception as e:  # noqa: BLE001 — any crash fails this stream only; the worker keeps going
            if STOPPING.is_set():          # we killed it ourselves for a restart: resume later, not a failure
                print(f"job {j['id']}: stage {stage} interrupted by server stop; it resumes on next start")
                return
            x = job(j["id"])
            if _current.get("halted") or (x and x["status"] in ("paused", "cancelled")):
                print(f"job {j['id']}: stage {stage} stopped on purpose; it runs again on Continue")
                set_status(agent, "idle", "Stopped by you" if workflow().get("by") != "limit" else "Paused: usage limit")
                continue
            if is_limit(e):
                _hit_limit(agent, j, stage, e)
                continue
            traceback.print_exc()
            msg = str(e)[:500]
            x = job(j["id"])
            if x and x["status"] != "cancelled":
                update(j["id"], status="failed", error=msg, progress="")
                set_status(agent, "error", f"Stuck at {STAGE_LABEL.get(stage)}")
                activity(agent, f"Problem at “{STAGE_LABEL.get(stage)}”: {msg[:220]}", kind="error", ref=j["id"])
                report_problem(agent, j, stage, msg)
        finally:
            _current["job"] = None


def report_problem(agent: str, j: dict, stage: str, msg: str):
    """Dakie escalates: notify the owner, and file a change request for Kodah when it looks like a system bug."""
    notify.send(f"{agent.upper()} is stuck", f"{j['title'][:80]}\nStage: {STAGE_LABEL.get(stage)}\n{msg[:400]}\n"
                "Retry it in Workflow, or approve Dakie's fix request for Kodah.")
    if isinstance(msg, str) and "not signed in" in msg:
        return
    approvals.request("system_change", "dakie", f"Fix request for Kodah: {STAGE_LABEL.get(stage)} failed",
                      f"{agent.upper()} hit an error on “{j['title'][:60]}”:\n{msg[:600]}\n\nApprove to let Kodah "
                      "investigate and fix it (uses Claude credits).",
                      {"prompt": f"The Agent-zee job {j['id']} (project {j.get('project')}) failed at stage "
                                 f"'{stage}' with this error:\n{msg}\n\nThe job log is {log_path(j)}. Find the cause, fix it "
                                 "in the code or config (not by deleting data), test the fix, and explain what you changed. "
                                 "Tell me if I need to retry the job or restart the server.", "job": j["id"]})


def start():
    threading.Thread(target=worker, daemon=True, name="pipeline").start()
