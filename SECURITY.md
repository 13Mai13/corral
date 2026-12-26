# Security policy

## Supported versions

Only the latest release of corral (`corral-agents` on PyPI) gets security fixes. Please update
before reporting: `uv tool upgrade corral-agents`, or `brew upgrade corral`.

## Reporting a vulnerability

Please **don't open a public issue**. Use **Report a vulnerability** on the
[Security tab](https://github.com/13Mai13/corral/security/advisories/new), which only the
maintainer can see.

Include what an attacker controls, what it lets them do, and how to reproduce it (corral's
version, OS, terminal, tmux version). `corral --demo` is a safe place to show it without real
sessions.

You'll get a first reply **within a week**. Once a fix is released, the advisory is published
with credit to you, unless you'd rather stay anonymous.

## What corral trusts, and what it doesn't

corral runs locally and only talks to GitHub through your own `gh` login. Its weak spots are
places where text from somewhere else ends up somewhere that could run it. These are the
things most worth reporting:

- **Outside text becoming a command.** PR and issue titles (GitHub notifications), session
  names and Claude's generated titles reach desktop notifications (AppleScript), tmux (formats
  like `#(…)` run commands), the sidebar (markup) and the shell. All of it must stay plain text.
- **The Claude Code hook** (`plugin/hooks/event.sh`), which reads JSON from Claude Code and
  writes corral's state files.
- **tmux and your sessions:** anything that makes corral type into, move or close a pane or
  session it shouldn't, or reach a tmux server other than its own.
- **The state folder** (`~/.local/state/corral`): anything that lets a crafted state or event
  file make corral do more than display it.
- **How corral reaches you:** the PyPI package, the Homebrew formula and the release workflow.

Prompt injection *inside* Claude (for example a PR description trying to talk the agent into
something after you start a session on it with `Ctrl-S`) is a risk of agents in general, not a
corral vulnerability. corral's own prompt for those sessions tells Claude never to post, push
or approve without asking, but reports that weaken that are still welcome.
