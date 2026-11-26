# Dakie Agent-zee

A local AI team that runs the Dakie Clips workflow end to end, shown as a 3D voxel office.
Everything runs on your Mac at **http://localhost:4747**. No cloud hosting.

| Agent | Job |
|---|---|
| **DAKIE** (Manager) | Approves every step, escalates to you, sends daily/weekly reports, runs the weekly meeting |
| **LUKIE** (Researcher) | Finds 5 high-view GTA 6 streams a day; weekly viral-Shorts insights |
| **EDITH** (Editor) | Rights check, scan, top 20 moments, edits and renders 10 clips per stream, one stream at a time |
| **POSEO** (Publisher) | Titles, captions, hashtags, SEO; builds the publish plan and posts |
| **KODAH** (System Builder) | Claude Code inside the app: you chat with him to change the system |
| **JANNET** (Cleaner) | Moves published projects' working files to the Trash |

## Start / stop

```bash
agentzee start      # starts the server and opens the browser
agentzee stop
agentzee restart
agentzee status
agentzee logs
agentzee login      # one-time: sign the Claude engine in with your Claude plan
```

## How it works

- **Server**: `server/app.py` (Python standard library, uses the Dakie Clips venv). Binds to 127.0.0.1 only.
- **Workflow engine**: `server/pipeline.py`. Each stage is either a `dakie` CLI command (no credits) or a
  headless Claude Code run as the matching agent (`claude -p`, with the shared BRAIN as its system prompt).
- **Approvals**: `server/approvals.py`. Settings decide whether Dakie (AI or rule check) or you decide each gate.
  System changes and RED rights always need you. Publishing defaults to you.
- **BRAIN**: `brain/` (built-in docs) + `~/DakieClips/agentzee/brain/` (your uploads and knowledge notes).
- **Office**: `web/office.js` (three.js). Animations run in the browser only and cost no credits.
  Day/Night shift follows Philippine time.
- **Messaging**: Telegram bot (two-way approvals), WhatsApp Cloud API (one-way), macOS notifications.
- **Data**: `~/DakieClips/agentzee/` (settings, approvals, jobs, activity, reports, Kodah sessions, secrets.json with 600 permissions).
