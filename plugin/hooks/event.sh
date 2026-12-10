#!/bin/sh
# Record the latest hook event of this session for the agent-multiplexer sidebar.
# Never blocks Claude: no output, always exit 0.
dir="${CC_SIDEBAR_STATE:-$HOME/.local/state/cc-sidebar}/events"
input=$(cat)
command -v jq >/dev/null 2>&1 || exit 0
sid=$(printf '%s' "$input" | jq -r '.session_id // empty' 2>/dev/null)
[ -n "$sid" ] || exit 0
case "$sid" in */*|*..*) exit 0 ;; esac
mkdir -p "$dir" 2>/dev/null || exit 0
if [ "$(printf '%s' "$input" | jq -r '.hook_event_name' 2>/dev/null)" = "SessionEnd" ]; then
  rm -f "$dir/$sid.json"
  exit 0
fi
printf '%s' "$input" | jq -c --arg ts "$(date +%s)" '{
    event: .hook_event_name,
    type: (.notification_type // null),
    message: (.message // null),
    ts: ($ts | tonumber)
  }' > "$dir/$sid.json.$$" 2>/dev/null && mv -f "$dir/$sid.json.$$" "$dir/$sid.json"
rm -f "$dir/$sid.json.$$"
exit 0
