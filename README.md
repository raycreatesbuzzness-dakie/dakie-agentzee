# Dakie Agent-zee

**The AI team that runs [Dakie Clips](https://github.com/raycreatesbuzzness-dakie/dakie-clips).**
Six AI agents research viral GTA 6 streams, clip them, review, write the SEO and publish, while you
watch them work in a 3D voxel office on your own Mac (http://localhost:4747).

## The Dakie family

Two repos, one workflow:

| Repo | What it is | You use it to… |
|---|---|---|
| [**dakie-clips**](https://github.com/raycreatesbuzzness-dakie/dakie-clips) | The clipping **engine**: a Claude Code skill + `dakie` CLI (rights check, scan, top 20, edit, render, SEO, publish) | Clip one stream by hand: `dakie_clips <url>` in Claude Code |
| [**dakie-agentzee**](https://github.com/raycreatesbuzzness-dakie/dakie-agentzee) (this repo) | The **team**: agents, approvals, BRAIN, scheduler, reports and the 3D office that drive the engine | Run the whole daily workflow (2 streams → 20 clips) on autopilot with approvals |

```
            you (approvals: web UI · Telegram · WhatsApp)
                              │
        ┌──────────── dakie-agentzee ─────────────┐
        │ DAKIE  LUKIE  EDITH  POSEO  KODAH JANNET │   3D office · BRAIN · reports
        └───────────────┬─────────────────────────┘
                        │  dakie init / scan / prepare / render / package / publish
        ┌───────────────▼─────────────────────────┐
        │              dakie-clips                 │   yt-dlp · whisper · ffmpeg · platform APIs
        └──────────────────────────────────────────┘
```

Same workflow in both: **research → rights → top 20 → pick 10 → edit → review → SEO → publish → clean up.**
In dakie-clips you are the approver in chat; in Agent-zee, Dakie approves the steps you hand him and asks you for the rest.
Each gate (Settings → Who approves what) is **Dakie decides**, **I decide**, or **I decide, Dakie after N min**
(default for the Top 10 step, N = 5, adjustable): you get the alert first, and if you don't answer in time
Dakie reviews and decides himself. Whoever answers first wins; the timer is saved, so it survives a restart.
Test: `python3 tests/test_takeover.py`.

## The team

| Agent | Role | Job |
|---|---|---|
| **DAKIE** | Manager | Approves every step, escalates to you, daily/weekly reports, weekly meeting |
| **LUKIE** | Researcher | 2 high-view GTA 6 streams a day; weekly viral-Shorts insights |
| **EDITH** | Editor | Top 20 moments, edits and renders 10 clips per stream, one stream at a time |
| **POSEO** | Publisher | Titles, captions, hashtags, SEO; publish plan; posting |
| **KODAH** | System Builder | Claude Code inside the app: chat with him to change either repo |
| **JANNET** | Cleaner | Moves published projects' working files to the Trash |

## Install (macOS)

```bash
git clone https://github.com/raycreatesbuzzness-dakie/dakie-agentzee ~/Dakie/dakie-agentzee
~/Dakie/dakie-agentzee/install.sh
```

The installer also installs **dakie-clips** (the engine) into `~/Dakie/dakie-clips` if it isn't there yet, links
both into `~/.claude/skills/` so Claude Code loads them as skills, and adds the `agentzee` command.
Keep the real folders outside `~/.claude`: Claude Code protects that folder, so Kodah couldn't edit code there.
Then sign the agents' Claude engine in once and start:

```bash
agentzee login
agentzee start
```

## Commands

```bash
agentzee start | stop | restart | status | logs
agentzee login      # one-time Claude sign-in for the agents (uses your Claude plan)
agentzee update     # pulls both dakie-agentzee and dakie-clips, then restarts
agentzee autostart on|off   # start by itself at login and restart after a crash (macOS LaunchAgent)
```

With auto-start on, every time the Mac turns on: unfinished streams resume from their last finished step,
and any daily routine whose time has passed (research, report, cleanup) runs once for that day.
Nothing runs while the Mac is off or asleep.

## How it works

- **Server** `server/app.py`: Python standard library on the dakie-clips venv, bound to 127.0.0.1 only.
- **Workflow engine** `server/pipeline.py`: mechanical steps call the `dakie` CLI (no credits); judgment steps run
  headless Claude Code as the matching agent with the shared BRAIN as its system prompt.
- **Approvals** `server/approvals.py`: per gate, Dakie (AI/rule check) or you. System changes and RED rights always need you; publishing defaults to you.
- **BRAIN** `brain/` + `~/DakieClips/agentzee/brain/`: core workflow, agent playbooks, the dakie-clips skill docs, your uploaded `.md` skills.
- **Office** `web/office.js` (three.js): runs only in the browser, costs no credits. Day/Night follows Philippine time.
- **Messaging**: Telegram (two-way approvals), WhatsApp Cloud API (one-way), macOS notifications.
- **Data** `~/DakieClips/agentzee/`; projects are shared with dakie-clips in `~/DakieClips/projects/`.

## Compatibility

Built against dakie-clips `5e440f5` (v2 layout, TikTok Direct Post). The contract between the repos is the
`dakie` CLI and the project folder layout (`analysis/top20.json`, `clips/clip_NN/plan.json`, `final/`).
Change one, update the other.

## License

MIT, same as dakie-clips.
