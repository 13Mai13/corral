# agent-multiplexer (Claude Code plugin)

Hooks that tell the [agent-multiplexer](https://github.com/13Mai13/agent-multiplexer)
sidebar what each Claude Code session is doing: working, asking for permission,
or finished.

On `UserPromptSubmit`, `PreToolUse`, `PostToolUse`, `Notification` and `Stop`,
the hook writes the session's latest event to
`~/.local/state/cc-sidebar/events/<session_id>.json`. On `SessionEnd` it removes
that file. It prints nothing, never blocks, and always exits 0. It needs `jq`.
