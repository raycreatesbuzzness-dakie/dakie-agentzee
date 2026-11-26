#!/bin/sh
# Dakie Agent-zee installer. Installs the dakie-clips engine first if needed, then the agentzee command.
set -e
APP="$(cd "$(dirname "$0")" && pwd -P)"
ENGINE="$(cd "$HOME/.claude/skills/dakie-clips" 2>/dev/null && pwd -P || echo "$HOME/Dakie/dakie-clips")"
ENGINE_REPO="https://github.com/raycreatesbuzzness-dakie/dakie-clips"

# Code lives in ~/Dakie/… (Claude Code protects ~/.claude, which would block Kodah's edits);
# ~/.claude/skills/ only holds links to it so both skills still load.
if [ ! -f "$ENGINE/SKILL.md" ]; then
  echo "Installing the clipping engine (dakie-clips)…"
  mkdir -p "$HOME/Dakie"
  git clone "$ENGINE_REPO" "$ENGINE"
fi
mkdir -p "$HOME/.claude/skills"
[ -e "$HOME/.claude/skills/dakie-clips" ] || ln -s "$ENGINE" "$HOME/.claude/skills/dakie-clips"
[ -e "$HOME/.claude/skills/dakie-agentzee" ] || ln -s "$APP" "$HOME/.claude/skills/dakie-agentzee"
case "$APP" in "$HOME/.claude/"*) echo "Note: move this folder to ~/Dakie/dakie-agentzee (and link it into ~/.claude/skills) so Kodah can edit the code.";; esac
if [ ! -x "$HOME/.dakie_clips/venv/bin/python" ]; then
  echo "Setting up dakie-clips (Python, ffmpeg, whisper…)"
  sh "$ENGINE/install.sh"
fi

mkdir -p "$HOME/.local/bin" "$HOME/DakieClips/agentzee"
chmod +x "$APP/bin/agentzee"
ln -sf "$APP/bin/agentzee" "$HOME/.local/bin/agentzee"
case ":$PATH:" in *":$HOME/.local/bin:"*) ;; *) echo 'Add to your shell: export PATH="$HOME/.local/bin:$PATH"';; esac

echo "Done. Next:"
echo "  agentzee login   # once: sign the agents' Claude engine in"
echo "  agentzee start   # opens http://localhost:4747"
