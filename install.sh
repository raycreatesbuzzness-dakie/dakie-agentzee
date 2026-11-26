#!/bin/sh
# Dakie Agent-zee installer. Installs the dakie-clips engine first if needed, then the agentzee command.
set -e
APP="$(cd "$(dirname "$0")" && pwd -P)"
ENGINE="$HOME/.claude/skills/dakie-clips"
ENGINE_REPO="https://github.com/raycreatesbuzzness-dakie/dakie-clips"

if [ ! -f "$ENGINE/SKILL.md" ]; then
  echo "Installing the clipping engine (dakie-clips)…"
  git clone "$ENGINE_REPO" "$ENGINE"
fi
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
