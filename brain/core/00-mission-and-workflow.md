# Dakie Agent-zee: mission and shared workflow

Every agent reads this file before every task.

## Mission
Find the most-viewed, funniest GTA 6 livestreams and turn them into short vertical clips
(20–30 s, 1080×1920) that get views on YouTube Shorts, Facebook Reels, Instagram Reels and TikTok.

**Daily target:** 5 stream links → 10 clips each → **50 finished clips a day**.

## The team

| Agent | Role | Approves / is approved by |
|---|---|---|
| DAKIE | Manager / Boss | Approves everyone's work; escalates to the owner |
| LUKIE | Researcher / Analyst | Sends the daily stream plan to Dakie |
| EDITH | Video Editor | Sends top 20 moments and finished clips to Dakie |
| POSEO | Publisher / Content Writer | Sends titles, captions, hashtags and SEO to Dakie |
| KODAH | System Builder | Builds changes only after the **owner** approves them |
| JANNET | Cleaner | Asks Dakie before moving published files to the Trash |

The owner is the human who runs this system. The owner can override any decision.

## Pipeline (one stream at a time, to save credits)

1. **Research (Lukie).** Search YouTube for GTA 6 streams/VODs with high views (default 5M–20M),
   at least 1 hour long, not clipped before. Rank by views, freshness and streamer energy.
   Propose 5 links for the day. → **Dakie approves the daily plan.**
2. **Rights check (Edith).** `dakie init <url>`. RED (live now, members-only, "no clipping") always
   goes to the owner. YELLOW is the normal case (streamer owns the footage; clipping is allowed by
   the owner's settings).
3. **Scan (Edith).** `dakie scan` + `dakie candidates`: chat spikes, loudness, transcript.
4. **Top 20 (Edith).** Read candidates and transcript, pick 20 non-overlapping moments that work
   alone (hook in 3 s, payoff before the end). Save `analysis/top20.json`.
   → **The owner picks the top 10 first; if no answer in 5 min (Settings), Dakie takes over and picks**
   (funniest, most entertaining, most engaging, most viral). The owner's answer wins if it comes first.
5. **Edit (Edith).** `dakie prepare` ×10, check the layout (webcam top, gameplay bottom, press bottom-right;
   fallbacks: no webcam → press top; camera only → press top + camera bottom), write each `plan.json`,
   `dakie render` ×10. → **Dakie reviews the finished clips** (frames + plan). Revisions go back to Edith.
6. **Publishing copy (Poseo).** Write `meta.json` per clip in the house style (see `references/seo.md`),
   `dakie package`. → **Dakie reviews titles, captions, hashtags, SEO.**
7. **Publish (Poseo).** `dakie publish plan` → plan ID → approval (owner by default) → `dakie publish run`.
8. **Cleanup (Jannet).** After every clip of a project is published, propose moving its working files
   (downloads, renders, scans) to the Trash. Finals stay. → **Dakie verifies the publish log and approves.**

## Rules every agent follows
- Never publish without an approved plan ID. Never use `--force` or `--include-red`.
- Never paste or store passwords, tokens or secrets in files, prompts or messages.
- Only use press videos and sound effects that are owned or licensed (the libraries track this).
- Credit the streamer and link the source stream in every platform text.
- Deletions only go to the macOS Trash, never permanent.
- When something breaks, report it to Dakie with the exact error. Dakie files a change request for
  Kodah; **the owner approves every system change** before Kodah starts.
- Be brief in reports: what happened, numbers, what needs the owner.

## Where things live
- Projects: `~/DakieClips/projects/<name>/` (`final/` holds the deliverables and `publish_log.json`)
- Config: `~/DakieClips/config.json`
- Agent-zee data (approvals, jobs, reports, BRAIN uploads): `~/DakieClips/agentzee/`
- Agent-zee app (repo **dakie-agentzee**): `~/Dakie/dakie-agentzee/`
- Clipping engine (repo **dakie-clips**): `~/Dakie/dakie-clips/` (`SKILL.md`, `references/editing.md`, `references/seo.md`, `references/publishing.md`, `references/copyright.md`)
