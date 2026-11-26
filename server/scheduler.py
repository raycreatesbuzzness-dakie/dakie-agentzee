"""Daily/weekly routines (PH time), reports and the weekly agent meeting."""
from __future__ import annotations

import json
import threading
import time
import traceback
from datetime import datetime, timedelta

import approvals
import notify
import pipeline
import research
from agents import ClaudeError, run_claude, say, set_status
from store import (DATA, PH, PROJECTS, activity, all_stats, bus, now, ph_day, ph_now, read_json,
                   recent_activity, settings, stats_for, write_json)

STATE = DATA / "schedule_state.json"
REPORTS = DATA / "reports"


def _ran(key: str) -> bool:
    return (read_json(STATE, {}) or {}).get(key) == ph_day()


def _mark(key: str):
    s = read_json(STATE, {}) or {}
    s[key] = ph_day()
    write_json(STATE, s)


def _due(hhmm: str) -> bool:
    h, m = map(int, hhmm.split(":"))
    n = ph_now()
    return (n.hour, n.minute) >= (h, m)


def loop():
    if not STATE.exists():           # first launch: don't catch up on today's routines
        write_json(STATE, {k: ph_day() for k in ("research", "cleanup", "daily_report")})
    time.sleep(20)
    while True:
        try:
            s = settings()
            if s["autopilot"]:
                if _due(s["research_time"]) and not _ran("research"):
                    _mark("research")
                    threading.Thread(target=pipeline.run_research, args=("schedule",), daemon=True).start()
                    if ph_now().weekday() == s["weekly_day"] and s.get("weekly_insights", True):
                        threading.Thread(target=lukie_insights, daemon=True).start()
                if _due(s["cleanup_time"]) and not _ran("cleanup"):
                    _mark("cleanup")
                    threading.Thread(target=pipeline.run_cleanup, args=("schedule",), daemon=True).start()
            if _due(s["report_time"]) and not _ran("daily_report"):
                _mark("daily_report")
                send_daily_report()
                if ph_now().weekday() == s["weekly_day"]:
                    weekly_meeting()
                    send_weekly_report()
        except Exception:  # noqa: BLE001
            traceback.print_exc()
        time.sleep(30)


# ---------------------------------------------------------------- numbers
def publish_entries(since: float, until: float | None = None) -> list[dict]:
    out = []
    for f in PROJECTS.glob("*/final/publish_log.json"):
        for e in read_json(f, []) or []:
            if e.get("ok") and since <= e.get("time", 0) < (until or 9e12):
                out.append({**e, "project": f.parent.parent.name})
    return out


def day_bounds(day: str) -> tuple[float, float]:
    d = datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=PH)
    return d.timestamp(), (d + timedelta(days=1)).timestamp()


def summary(day: str | None = None) -> dict:
    day = day or ph_day()
    a, b = day_bounds(day)
    posts = publish_entries(a, b)
    by = {}
    for e in posts:
        by[e["platform"]] = by.get(e["platform"], 0) + 1
    st = stats_for(day)
    errors = [x for x in recent_activity(400, since=a) if x["kind"] == "error" and x["t"] < b]
    jobs = pipeline.jobs()
    return {"day": day, "streams_found": int(st.get("streams_found", 0)), "clips_edited": int(st.get("clips_edited", 0)),
            "posts": len(posts), "by_platform": by, "storage_freed_gb": st.get("storage_freed_gb", 0),
            "streams_done": int(st.get("streams_done", 0)), "errors": [f"{e['agent'].upper()}: {e['text'][:120]}" for e in errors[:6]],
            "pending": len(approvals.listing("pending")),
            "queue": len([j for j in jobs if j["status"] in ("running", "waiting", "paused")]),
            "target": settings()["links_per_day"] * settings()["clips_per_stream"]}


def daily_text(s: dict) -> str:
    plat = ", ".join(f"{k} {v}" for k, v in s["by_platform"].items()) or "none"
    lines = [f"📊 Dakie's daily report — {s['day']}",
             f"Streams found: {s['streams_found']} · finished: {s['streams_done']}",
             f"Clips edited: {s['clips_edited']} / target {s['target']}",
             f"Posts live: {s['posts']} ({plat})",
             f"Storage freed: {s['storage_freed_gb']} GB",
             f"Waiting for you: {s['pending']} approval(s) · streams in queue: {s['queue']}"]
    if s["errors"]:
        lines.append("Problems:\n- " + "\n- ".join(s["errors"]))
    else:
        lines.append("No problems today. 👍")
    return "\n".join(lines)


def send_daily_report(day: str | None = None) -> dict:
    s = summary(day)
    text = daily_text(s)
    REPORTS.mkdir(exist_ok=True)
    rep = {"id": f"daily-{s['day']}", "kind": "daily", "day": s["day"], "text": text, "data": s, "t": now()}
    write_json(REPORTS / f"{rep['id']}.json", rep)
    sent = notify.send("Daily report", text)
    activity("dakie", f"Sent you the daily report: {s['clips_edited']} clips edited, {s['posts']} posts live"
             + (f", {len(s['errors'])} problem(s)" if s["errors"] else ", 0 blocked"), kind="report", ref=rep["id"])
    bus.emit("report", rep)
    rep["sent"] = sent
    return rep


def youtube_views(entries: list[dict], limit: int = 40) -> list[dict]:
    """POSEO's performance check: current views of recent YouTube uploads (yt-dlp, no credits)."""
    import yt_dlp
    out = []
    yt = [e for e in entries if e["platform"] == "youtube" and e.get("url")][-limit:]
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "skip_download": True}) as y:
        for e in yt:
            try:
                i = y.extract_info(e["url"], download=False)
                out.append({"url": e["url"], "title": i.get("title"), "views": i.get("view_count") or 0,
                            "likes": i.get("like_count") or 0, "project": e["project"], "clip": e["clip"]})
            except Exception:  # noqa: BLE001
                continue
    return sorted(out, key=lambda x: -x["views"])


def send_weekly_report() -> dict:
    end = ph_day()
    days = [(datetime.strptime(end, "%Y-%m-%d") - timedelta(days=i)).strftime("%Y-%m-%d") for i in range(6, -1, -1)]
    sums = [summary(d) for d in days]
    a, _ = day_bounds(days[0])
    perf = []
    try:
        perf = youtube_views(publish_entries(a))
    except Exception:  # noqa: BLE001
        pass
    tot = lambda k: sum(s[k] for s in sums)  # noqa: E731
    lines = [f"🗓️ Dakie's weekly report — {days[0]} to {end}",
             f"Streams found {tot('streams_found')} · finished {tot('streams_done')}",
             f"Clips edited {tot('clips_edited')} (target {sums[-1]['target'] * 7})",
             f"Posts live {tot('posts')}",
             f"Storage freed {round(sum(s['storage_freed_gb'] for s in sums), 1)} GB"]
    if perf:
        lines.append("Top YouTube Shorts this week:")
        lines += [f"{i}. {p['views']:,} views — {p['title'][:60]}" for i, p in enumerate(perf[:5], 1)]
        low = [p for p in perf if p["views"] < 200]
        if low:
            lines.append(f"Poseo: {len(low)} Shorts under 200 views; she'll test stronger hooks in titles next week.")
    text = "\n".join(lines)
    rep = {"id": f"weekly-{end}", "kind": "weekly", "day": end, "text": text,
           "data": {"days": sums, "top": perf[:15]}, "t": now()}
    write_json(REPORTS / f"{rep['id']}.json", rep)
    notify.send("Weekly report", text)
    activity("dakie", "Sent you the weekly report", kind="report", ref=rep["id"])
    bus.emit("report", rep)
    return rep


def weekly_meeting() -> dict:
    """Everyone walks to the 3F meeting room; each agent reports from real numbers (no credits)."""
    bus.emit("meeting", {"start": True})
    for a in ("dakie", "lukie", "edith", "poseo", "kodah", "jannet"):
        set_status(a, "meeting", "Weekly team meeting")
    s = summary()
    jobs = pipeline.jobs()
    failed = [j for j in jobs if j["status"] == "failed"]
    waiting = approvals.listing("pending")
    notes = [f"# Weekly agent meeting — {ph_day()}", "",
             f"**DAKIE:** Welcome, team. {len(waiting)} approval(s) are waiting and {len(failed)} stream(s) are stuck.",
             f"**LUKIE:** {s['streams_found']} streams found today. Next: keep the 5M–20M band fresh; flag non-English picks.",
             f"**EDITH:** {s['clips_edited']} clips edited today. Stuck jobs: " +
             (", ".join(j['title'][:40] for j in failed[:3]) or "none") + ".",
             f"**POSEO:** {s['posts']} posts today ({', '.join(f'{k} {v}' for k, v in s['by_platform'].items()) or 'none'}). "
             "Instagram uploads are manual until the API issue is fixed.",
             "**KODAH:** Open fix requests: " + str(len([w for w in waiting if w['kind'] == 'system_change'])) + ".",
             f"**JANNET:** Freed {s['storage_freed_gb']} GB today.", "",
             "## Pending", *[f"- {w['label']}: {w['title']}" for w in waiting[:10]], "",
             "## Improvements to ask Kodah for", "- (add ideas here; approve them as system changes)"]
    p = DATA / "brain" / "knowledge" / f"meeting-{ph_day()}.md"
    p.write_text("\n".join(notes))
    activity("dakie", "Held the weekly team meeting in the 3F meeting room. Notes are in the BRAIN.", kind="report")
    bus.emit("brain", {})

    def end():
        time.sleep(90)
        for a in ("dakie", "lukie", "edith", "poseo", "kodah", "jannet"):
            set_status(a, "idle", "Back to work")
        bus.emit("meeting", {"start": False})
    threading.Thread(target=end, daemon=True).start()
    return {"notes": str(p)}


def lukie_insights():
    set_status("lukie", "working", "Studying viral GTA 6 Shorts")
    try:
        shorts = research.collect_viral_shorts()
        prompt = ("Here are the most-viewed GTA 6 Shorts on YouTube right now (title, views, channel):\n" +
                  json.dumps(shorts, ensure_ascii=False) +
                  "\n\nWrite a short insights note in Markdown for Poseo (titles, captions, hashtags) and Edith "
                  "(hooks, formats): patterns in titles that get views, hook words, emoji use, hashtag sets, trending "
                  "topics/characters/streamers, formats to copy, and 5 title templates. Max 400 words. Start with "
                  f"'# GTA 6 Shorts insights — {ph_day()}'.")
        r = run_claude("lukie", prompt, cwd=DATA, tools=[], log=DATA / "logs" / f"lukie-{ph_day()}.log")
        (DATA / "brain" / "knowledge" / f"insights-{ph_day()}.md").write_text(r["text"])
        activity("lukie", "Studied this week's viral GTA 6 Shorts and added an insights note to the BRAIN.", kind="report")
        bus.emit("brain", {})
    except (ClaudeError, Exception) as e:  # noqa: BLE001
        activity("lukie", f"Couldn't finish the weekly insights: {str(e)[:160]}", kind="error")
    finally:
        set_status("lukie", "idle", "Insights done")


def reports() -> list[dict]:
    out = [read_json(p) for p in sorted(REPORTS.glob("*.json"), reverse=True)[:60]]
    return [r for r in out if r]


def status_text() -> str:
    return daily_text(summary())


def start():
    threading.Thread(target=loop, daemon=True, name="scheduler").start()
