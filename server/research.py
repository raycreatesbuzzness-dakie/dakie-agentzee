"""LUKIE's research: find high-view GTA 6 streams on YouTube (no Claude credits used)."""
from __future__ import annotations

import re
import time
import urllib.parse

from store import DATA, PROJECTS, activity, bump, now, ph_day, read_json, settings, write_json

SEARCHES = [
    "gta 6 stream", "gta 6 live", "gta 6 livestream", "playing gta 6", "gta 6 first time",
    "gta 6 gameplay live", "ishowspeed gta 6", "kai cenat gta 6", "caseoh gta 6", "xqc gta 6",
    "jynxzi gta 6", "typical gamer gta 6", "the burnt peanut gta 6", "agent 00 gta 6",
    "sketch gta 6", "adin ross gta 6", "duke dennis gta 6", "fanum gta 6", "tgg gta 6", "lacy gta 6",
]
SORTS = {"views": "CAM%253D", "views_live": "CAMSAkAB", "week_live": "CAMSBAgDQAE", "today_live": "CAMSBAgCQAE"}
NON_EN = re.compile(
    r"\b(siap|tamat|bhai|hai|kya|nahi|jugando|jogando|primera|primeira|parte|desde|para|ao vivo|en vivo|"
    r"directo|nuevo|jugamos|vamos|jogo|jeu|joue|découverte|spielen|zum ersten mal|erste mal|"
    r"giochiamo|oynuyoruz|canlı|gramy|deutsch|español|espanol|português|portugues|français|francais|"
    r"italiano|türkçe|hindi|bahasa|indonesia|tagalog|pinoy|russian|русский|"
    r"gameplay #\d|\[(es|pt|br|fr|de|it|tr|id|hi|ru)\]|\((es|pt|br|fr|de|it|tr|id|hi|ru)\))\b", re.I)
GTA = re.compile(r"gta\s*(6|vi)\b|grand theft auto (6|vi)\b", re.I)
BLOCK_CHANNELS = {"Rockstar Games"}
# big non-English streamers whose titles look English (captions are English only)
NON_EN_CHANNELS = {"mythpat", "carryislive", "carryminati", "techno gamerz", "total gaming", "windah basudara",
                   "triggered insaan", "live insaan", "ujjwal", "bbs", "elrubiusomg", "ibai", "auronplay", "el mariana",
                   "gaules", "loud coringa", "papaplatte", "montanablack", "squeezie", "amixem"}
NO_REACTION = re.compile(r"walkthrough|no commentary|longplay|full movie|all cutscenes", re.I)


def used_ids() -> set[str]:
    ids = set()
    for f in PROJECTS.glob("*/info.json"):
        i = read_json(f, {}) or {}
        if i.get("id"):
            ids.add(i["id"])
    for j in (read_json(DATA / "jobs.json", []) or []):
        if j.get("video_id"):
            ids.add(j["video_id"])
    return ids


def _search(query: str, sort: str, n: int = 20) -> list[dict]:
    import yt_dlp  # from the dakie venv
    url = f"https://www.youtube.com/results?search_query={urllib.parse.quote_plus(query)}&sp={SORTS[sort]}"
    with yt_dlp.YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True,
                           "skip_download": True, "playlistend": n}) as y:
        r = y.extract_info(url, download=False) or {}
    return [e for e in (r.get("entries") or []) if e and e.get("id")]


def english_ish(title: str) -> bool:
    ascii_ratio = sum(c.isascii() for c in title) / max(1, len(title))
    return ascii_ratio > 0.8 and not NON_EN.search(title)


def is_english(title: str, channel: str) -> bool:
    """Best guess that the stream is spoken in English: English-looking title, channel name
    in Latin letters, and not a known non-English streamer."""
    ch = channel.lower()
    ch_ascii = sum(c.isascii() for c in channel) / max(1, len(channel))
    return english_ish(title) and ch_ascii > 0.8 and ch not in NON_EN_CHANNELS


def score(e: dict) -> float:
    v = e.get("view_count") or 0
    s = v / 1_000_000
    t = (e.get("title") or "").lower()
    for w, b in (("first time", 1.5), ("beat", 1.0), ("rob", 1.0), ("chaos", 1.0), ("100%", 0.8),
                 ("funny", 0.8), ("rage", 0.8), ("police", 0.6), ("exploring", 0.5), ("day 1", 0.8)):
        if w in t:
            s += b
    if e.get("live_status") == "was_live":
        s += 1.0
    return round(s, 2)


def find_streams(limit: int | None = None, queries: list[str] | None = None, log=print) -> dict:
    """Search, filter and rank. Returns {"picks": [...5], "pool": [...]}."""
    st = settings()
    limit = limit or st["links_per_day"]
    lo, hi = st["min_views"], st["max_views"]
    min_dur = st["min_duration_min"] * 60
    max_dur = (st.get("max_duration_min") or 0) * 60  # 0 = no limit
    english_only = st.get("english_only", True)
    used = used_ids()
    seen, pool = set(), []
    for q in queries or SEARCHES:
        for sort in ("views", "views_live"):
            try:
                res = _search(q, sort)
            except Exception as e:  # noqa: BLE001
                log(f"search '{q}' failed: {e}")
                continue
            for e in res:
                vid = e["id"]
                if vid in seen:
                    continue
                seen.add(vid)
                title = e.get("title") or ""
                reason = None
                if not GTA.search(title):
                    reason = "not GTA 6"
                elif (e.get("channel") or "") in BLOCK_CHANNELS:
                    reason = "official trailer"
                elif (e.get("duration") or 0) < min_dur:
                    reason = "too short"
                elif max_dur and (e.get("duration") or 0) > max_dur:
                    reason = "too long"
                elif e.get("live_status") == "is_live":
                    reason = "live right now"
                elif english_only and not is_english(title, e.get("channel") or ""):
                    reason = "not English"
                elif NO_REACTION.search(title):
                    reason = "no streamer reactions (walkthrough)"
                elif vid in used:
                    reason = "already clipped"
                item = {"video_id": vid, "url": f"https://www.youtube.com/watch?v={vid}", "title": title,
                        "channel": e.get("channel") or e.get("uploader") or "", "views": e.get("view_count") or 0,
                        "duration": e.get("duration") or 0, "live_status": e.get("live_status"),
                        "query": q, "excluded": reason, "score": score(e)}
                pool.append(item)
            time.sleep(0.4)
    ok = [p for p in pool if not p["excluded"]]
    in_range = sorted([p for p in ok if lo <= p["views"] <= hi], key=lambda p: -p["score"])
    # widen when the 5M–20M band runs dry: above the range first, then the best below it
    above = sorted([p for p in ok if p["views"] > hi], key=lambda p: p["views"])
    below = sorted([p for p in ok if p["views"] < lo], key=lambda p: -p["views"])
    picks, chans = [], {}
    for group, why in ((in_range, "in range"), (above, "above range"), (below, "below range")):
        for p in group:
            if len(picks) >= limit:
                break
            if chans.get(p["channel"], 0) >= 2:          # variety: max 2 per streamer per day
                continue
            p["band"] = why
            picks.append(p)
            chans[p["channel"]] = chans.get(p["channel"], 0) + 1
    return {"picks": picks, "pool": sorted(pool, key=lambda p: -p["views"])[:150], "created": now(),
            "day": ph_day(), "range": [lo, hi]}


def save_plan(plan: dict):
    write_json(DATA / "research" / f"{plan['day']}.json", plan)
    bump("streams_found", len([p for p in plan["pool"] if not p["excluded"]]))


def latest_plan() -> dict | None:
    files = sorted((DATA / "research").glob("*.json")) if (DATA / "research").exists() else []
    return read_json(files[-1]) if files else None


RISK_WORDS = re.compile(r"no clip|don'?t clip|do not clip|no reupload|dmca|copyright|concert|music video|"
                        r"watch ?party|movie|members? only", re.I)


def _platform(url: str) -> str:
    host = urllib.parse.urlparse(url or "").netloc.lower()
    for key, name in (("youtu", "YouTube"), ("twitch", "Twitch"), ("kick", "Kick"), ("tiktok", "TikTok"),
                      ("facebook", "Facebook"), ("fb.", "Facebook"), ("x.com", "X"), ("twitter", "X")):
        if key in host:
            return name
    return host.replace("www.", "") or "?"


def _rights_by_id() -> dict[str, dict]:
    """video id → saved rights check (from dakie init) for streams Edith already opened."""
    out = {}
    for f in PROJECTS.glob("*/info.json"):
        i = read_json(f, {}) or {}
        if i.get("id"):
            r = read_json(f.parent / "rights.json", {}) or {}
            if r:
                out[i["id"]] = r
    return out


def _copyright(item: dict, rights: dict | None) -> dict:
    """Label: strong (RED / clear red flags), normal (YELLOW), clear (GREEN), unchecked."""
    if rights:
        lvl = rights.get("level", "YELLOW")
        why = "; ".join(rights.get("issues") or []) or {"GREEN": "Reuse allowed by public signals",
                                                         "YELLOW": "Streamer owns the footage (normal case)"}.get(lvl, "")
        return {"level": {"RED": "strong", "GREEN": "clear"}.get(lvl, "normal"), "source": "rights check", "why": why[:300]}
    flags = []
    if item.get("live_status") == "is_live":
        flags.append("live right now")
    if item.get("availability") in ("subscriber_only", "premium_only", "needs_auth", "private"):
        flags.append(f"availability {item['availability']}")
    if m := RISK_WORDS.search(item.get("title") or ""):
        flags.append(f"title says “{m.group(0)}”")
    if flags:
        return {"level": "strong", "source": "title/status scan", "why": ", ".join(flags)}
    return {"level": "unchecked", "source": "", "why": "Edith checks rights when the stream is opened"}


def history() -> list[dict]:
    """Every stream Lukie found (all saved days, newest first) plus links the owner added by hand,
    with platform, length, language guess, copyright label and current status."""
    jobs = {j.get("video_id"): j for j in (read_json(DATA / "jobs.json", []) or []) if j.get("video_id")}
    rights = _rights_by_id()
    rows, seen = [], set()
    files = sorted((DATA / "research").glob("*.json"), reverse=True) if (DATA / "research").exists() else []
    for f in files:
        plan = read_json(f, {}) or {}
        picks = {p["video_id"] for p in plan.get("picks", [])}
        for p in plan.get("picks", []) + plan.get("pool", []):
            key = (plan.get("day"), p["video_id"])
            if key in seen:
                continue
            seen.add(key)
            rows.append({**p, "day": plan.get("day"), "picked": p["video_id"] in picks, "source": "lukie"})
    found = {r["video_id"] for r in rows}
    for vid, j in jobs.items():           # links added by hand (Twitch, Kick, …) never went through research
        if vid not in found:
            rows.append({"video_id": vid, "url": j.get("url"), "title": j.get("title") or j.get("url"),
                         "channel": j.get("channel") or "", "views": j.get("views") or 0,
                         "duration": j.get("duration") or 0, "day": j.get("day"), "picked": True,
                         "excluded": None, "band": None, "source": "owner"})
    for r in rows:
        j = jobs.get(r["video_id"])
        r["platform"] = _platform(r.get("url"))
        r["language"] = "English" if is_english(r.get("title") or "", r.get("channel") or "") else "Not English (likely)"
        r["copyright"] = _copyright(r, rights.get(r["video_id"]))
        if j:
            r["status"] = {"done": "clipped", "cancelled": "cancelled", "failed": "stuck",
                           "waiting": "waiting approval", "paused": "paused"}.get(j.get("status"), "in progress")
            r["stage"] = j.get("stage")
            r["job_id"] = j.get("id")
        elif r.get("excluded"):
            r["status"] = "skipped"
        else:
            r["status"] = "proposed" if r["picked"] else "found"
    return rows


def collect_viral_shorts(n_queries: int = 6) -> list[dict]:
    """Top GTA 6 Shorts for Lukie's weekly insights (flat search, no credits)."""
    out, seen = [], set()
    for q in ["gta 6 funny", "gta 6 streamer", "gta 6 reaction", "ishowspeed gta 6", "kai cenat gta 6",
              "gta 6 shorts"][:n_queries]:
        try:
            for e in _search(q + " #shorts", "views", 25):
                if e["id"] in seen or (e.get("duration") or 999) > 75:
                    continue
                seen.add(e["id"])
                out.append({"title": e.get("title"), "views": e.get("view_count") or 0,
                            "channel": e.get("channel"), "url": f"https://www.youtube.com/shorts/{e['id']}"})
        except Exception:  # noqa: BLE001
            continue
    return sorted(out, key=lambda x: -x["views"])[:60]


def log_found(plan: dict):
    p = plan["picks"]
    top = p[0] if p else None
    activity("lukie", f"Found {len(p)} streams for {plan['day']}"
             + (f" · top: {top['channel']} ({top['views'] / 1e6:.1f}M views)" if top else ""))
