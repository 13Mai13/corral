#!/bin/sh
# corral: the agent must never commit a TOAGENT: review comment (the marker can be changed in
# corral's config.toml). Before the agent's Bash tool runs a `git commit`, look for marker lines
# in the working tree's changes (staged, unstaged, new files: `git add -A && git commit` adds them
# in the same command). If there are any, block the command (exit 2) and tell the agent why.
# Anything else, or anything unexpected: let it run (exit 0).
input=$(cat)
command -v jq >/dev/null 2>&1 || exit 0
cmd=$(printf '%s' "$input" | jq -r '.tool_input.command // empty' 2>/dev/null)
printf '%s' "$cmd" | grep -Eq '(^|[;&|(`[:space:]])git([[:space:]]+[^;&|]*)?[[:space:]]commit([[:space:]]|$)' || exit 0
cwd=$(printf '%s' "$input" | jq -r '.cwd // empty' 2>/dev/null)
[ -n "$cwd" ] && cd "$cwd" 2>/dev/null || exit 0
git rev-parse --git-dir >/dev/null 2>&1 || exit 0
state="${CORRAL_STATE:-$HOME/.local/state/corral}"
marker=$(head -n 1 "$state/review-marker" 2>/dev/null)
[ -n "$marker" ] || marker="TOAGENT:"
found=$({ git diff --cached -U0 --no-color; git diff -U0 --no-color; } 2>/dev/null |
  awk -v m="$marker" '/^\+\+\+ /{f=substr($0,7); next} /^\+/ && index($0,m){print "  " f ": " substr($0,2)}')
new=$(git ls-files --others --exclude-standard 2>/dev/null | while IFS= read -r f; do
  grep -F -- "$marker" "$f" 2>/dev/null | sed "s|^|  $f: |"; done)
[ -z "$found$new" ] && exit 0
{
  echo "corral: not committing: these $marker review comments are in your changes, and they must never be committed:"
  [ -n "$found" ] && echo "$found"
  [ -n "$new" ] && echo "$new"
  echo "Address each one, delete its comment line, then commit."
} >&2
exit 2
