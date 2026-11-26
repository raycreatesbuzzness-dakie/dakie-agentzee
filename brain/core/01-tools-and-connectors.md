# Tools, connectors and skills used by Dakie Agent-zee

Everything the system needs, what each piece does, and its status on this Mac.
Agents read this to know which tool to reach for. Kodah keeps it up to date.

## 1. Core engine

| Piece | What it does | Used by | Status |
|---|---|---|---|
| **Claude Code CLI** (`claude -p`) | The AI brain for every agent step that needs judgment (ranking moments, writing edit plans, SEO copy, reviews, Kodah's coding). Runs headless with your Claude Pro/Max sign-in. | All agents | Bundled with the Claude app. **Sign in once**: open Terminal, run `agentzee login` |
| **Dakie Clips skill** (`~/.claude/skills/dakie-clips`, repo dakie-clips) | The clipping pipeline: rights check, scan, candidates, prepare, render, package, publish | Edith, Poseo | Installed |
| **`dakie` CLI** (`~/.local/bin/dakie`) | Command-line front end of the skill | Edith, Poseo, Jannet | Installed |
| **Agent-zee server** (`agentzee start`, repo dakie-agentzee) | Local web server on `http://localhost:4747`: UI, workflow engine, scheduler, approvals, notifications | Everyone | This app |

## 2. Media tools

| Tool | Purpose |
|---|---|
| yt-dlp | Stream search (Lukie), metadata, section downloads (Edith) |
| chat-downloader | Chat replay → hype spikes |
| faster-whisper | Transcripts and word-level captions |
| ffmpeg (imageio-ffmpeg build, has libass) | Cutting, layout, captions, loudness, contact sheets |
| OpenCV / mediapipe | Webcam (facecam) detection |
| Press library (`~/DakieClips/press_library`) | Licensed/owned hydraulic-press loops, one per clip |
| SFX library (`~/DakieClips/sfx_library`) | Licensed sound effects |

## 3. Publishing connectors (accounts in `~/DakieClips/accounts`)

| Platform | API | Notes |
|---|---|---|
| YouTube | YouTube Data API v3 (OAuth) | Default privacy: public |
| Facebook Page | Graph API `video_reels` | Works |
| Instagram | Graph API Reels (rupload) | Large clips fail with ProcessingFailedError → post manually |
| TikTok | Content Posting API (Direct Post) | Until TikTok approves the app: account must be **Private** during upload, posts land "Only me" |

## 4. Messaging (reports and approvals on your phone)

| Channel | Direction | Setup |
|---|---|---|
| **Telegram bot** (recommended) | Two-way: reports out, `/approve <id>` and `/reject <id>` back in | Settings → Notifications: bot token from @BotFather + your chat ID |
| **WhatsApp Cloud API** (Meta) | One-way: reports and approval alerts | Settings → Notifications: access token, phone-number ID, your number. Free tier needs a Meta WhatsApp test number; business-initiated messages need an approved template after 24 h |
| macOS notifications | Local alerts | Always on |
| Gmail connector (Claude app) | Optional e-mail reports from a Claude session | Already connected in the Claude app |

## 5. Claude app connectors / MCP available to you (outside the server)

Google Drive, Docs, Sheets (setup guide + content-strategy sheet), Gmail, Google Calendar,
Canva, Figma, Adobe (Firefly, Express, Stock), ElevenLabs (voice), Composio (hundreds of apps).
They live in the Claude app, not in the localhost server. Ask Kodah to wire one in when a workflow needs it.

## 6. Claude Code skills in use

| Skill | Use |
|---|---|
| `dakie-clips` | The whole clip pipeline |
| `xlsx` / `google-workspace` | Strategy spreadsheet, reports |
| `artifact-design`, `dataviz` | UI and charts |
| `skill-creator` | Kodah: packaging new skills uploaded to the BRAIN |

## 7. UI, 3D and motion

| Piece | Use |
|---|---|
| three.js r160 (vendored, `web/vendor`) | 3D voxel office, characters, elevator, day/night |
| Voxel character spec (`~/DakieClips/Ai Agents/AI-Agent-Characters`) | Agent models and colors |
| Waving GIFs (`AI-Agent-Waving`) | Profile pages |
| Dakie-Agent-zee-UI mockup | Layout, brand colors, panels |

Office animation runs entirely in your browser. It never calls Claude, so it costs no credits.
