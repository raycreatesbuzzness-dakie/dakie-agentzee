---
name: dakie-agentzee
description: Dakie Agent-zee, the local AI team (Dakie, Lukie, Edith, Poseo, Kodah, Jannet) that runs the Dakie Clips workflow with approvals and a 3D voxel office at http://localhost:4747. Use when the user asks to start, stop, restart or update Agent-zee, open the office, check what the agents are doing, approve or reject an agent request, or change the Agent-zee system. For clipping a single stream by hand use the dakie-clips skill instead.
---

# Dakie Agent-zee

Agent-zee (this repo, `~/.claude/skills/dakie-agentzee`) drives the **dakie-clips** engine
(`~/.claude/skills/dakie-clips`). Both follow the same workflow; read `README.md` for the map.

- Start/stop: `agentzee start|stop|restart|status|logs`; update both repos: `agentzee update`.
- The agents need the Claude engine signed in once: the user runs `agentzee login` in Terminal.
- State: `curl -s localhost:4747/api/state` (agents, pending approvals, jobs, today's numbers).
- Approvals belong to the user: only call `POST /api/approvals/<id>` with the decision the user gave in chat.
- Code: `server/` (Python), `web/` (UI + three.js office), `brain/` (shared knowledge). After server changes run
  `agentzee restart`. Keep the `dakie` CLI contract with dakie-clips in sync when changing either repo.
- Never read `~/DakieClips/accounts/` or `~/DakieClips/agentzee/secrets.json`.
