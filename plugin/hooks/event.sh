#!/bin/sh
# Record the latest hook event of this session for the corral sidebar.
# Never blocks Claude: no output, always exit 0.
dir="${CORRAL_STATE:-$HOME/.local/state/corral}/events"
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
# For tools: which one, and what it runs or touches (cut to 120 characters), so the sidebar
# can say what the agent is doing. Stays on this machine, in corral's state folder.
printf '%s' "$input" | jq -c --arg ts "$(date +%s)" '{
    event: .hook_event_name,
    type: (.notification_type // null),
    message: (.message // null),
    tool: (.tool_name // null),
    detail: ((.tool_input // {}) | (.command // .file_path // .notebook_path // .pattern // .url // .query // .description // null)
             | if . == null then null else (tostring | .[0:120]) end),
    ts: ($ts | tonumber)
  }' > "$dir/$sid.json.$$" 2>/dev/null && mv -f "$dir/$sid.json.$$" "$dir/$sid.json"
rm -f "$dir/$sid.json.$$"
exit 0
