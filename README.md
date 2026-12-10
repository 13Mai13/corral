# agent-multiplexer

**One terminal window for all your Claude Code sessions.** A sidebar lists every
live session. You can rename sessions, jump between them, see which ones are
waiting for you, and see how much you've spent today against your daily cap.

```
┌─ Ghostty ──────────────────────────────────────────────────────────────────────┐
│ Claude today       $84.20 / $300 │                                             │
│ ▓▓▓▓▓▓▓▓▓░░░░░░░░░░░░░░░░░░░░░░░ │  ✻ Running tests…                           │
│                                  │                                             │
│   1 🟢 api rate limiter          │                                             │
│       $31.07 · billing-api       │        the session you picked lives here    │
│ ▌ 2 🟡 sidebar plugin            │        (the "stage")                        │
│       $3.27 · agent-multiplexer  │                                             │
│   3 🟡 flaky test hunt           │                                             │
│       asks permission · $12.40   │                                             │
│   4 ⚪ blog draft                │                                             │
│       $0.85 · blog               │ ─────────────────────────────────────────── │
│                                  │ ❯                                           │
│ ⏎ open  r rename  n new  x kill  │ ─────────────────────────────────────────── │
└──────────────────────────────────┴─────────────────────────────────────────────┘
```

It's built on tmux, but you don't need to know tmux to use it. Each session runs
in its own hidden tmux window. Opening one swaps it onto the stage, so the
sidebar never moves.

## What it does

- **Every live session in one list**, in the order you started them, so session 3 is always session 3.
- **Status at a glance**
  - 🟢 working
  - 🟡 waiting for you: it finished since you last looked, or it's asking for permission
  - ⚪ idle

  Waiting rows are highlighted, not moved.
- **Rename.** The name is Claude's own session name (the one `/resume` shows). Renaming from the sidebar runs `/rename` in the session once its prompt box is empty. Renaming with `/rename` inside Claude shows up in the sidebar. The terminal title follows whichever session is on stage.
- **Today's spend.** The header shows `$spent / $cap` with a bar that turns yellow at 70% and red at 90%. You get a macOS notification at 80% and 95%. Each row also shows that session's spend today.
- **New sessions.** `n` opens an fzf picker over your recent Claude directories and `~/code/*`, with an optional name.
- **Picks up forgotten sessions.** On start, Claude panes left running in *detached* tmux sessions are moved in. Panes where Claude has exited are left alone.
- **Cleans up after itself.** When Claude exits, its pane closes and the stage shows the next waiting session (or the most recently active one).

## Install

Requires macOS (Linux should work, minus the notifications), tmux ≥ 3.2, [uv](https://docs.astral.sh/uv/), `jq`, and optionally `fzf`.

```sh
git clone git@github.com:13Mai13/agent-multiplexer.git ~/code/agent-multiplexer
cd ~/code/agent-multiplexer && uv sync

# The launcher. Don't put a file named `cc` on your PATH: that's the C compiler.
echo "alias cc='$HOME/code/agent-multiplexer/bin/cc-start'" >> ~/.zshrc
```

Install the Claude Code plugin. It's optional, but it's what makes "asking for
permission" show up as 🟡:

```sh
claude plugin marketplace add ~/code/agent-multiplexer
claude plugin install agent-multiplexer@agent-multiplexer
```

The plugin only affects Claude sessions started after you install it.

## Use

Open a terminal and type `cc`. Run it again from any terminal and it reattaches
to the same window.

| Where | Key | Does |
| --- | --- | --- |
| sidebar | `j` / `k`, arrows, mouse | move |
| sidebar | `Enter`, click | open the session on the stage |
| sidebar | `z` | open it full screen (sidebar hidden) |
| sidebar | `r` | rename |
| sidebar | `n` | new session |
| sidebar | `x` | kill (asks first) |
| anywhere in `cc` | `Alt+0` | focus the sidebar |
| anywhere in `cc` | `Alt+1` … `Alt+9` | open session N |
| anywhere in `cc` | ``Alt+` `` | back to the previous session |
| anywhere in `cc` | `Alt+w` | next session waiting for you |
| anywhere in `cc` | `Alt+z` | full screen on/off for the session on stage |

In full screen, `Alt+1`…`9`, ``Alt+` `` and `Alt+w` keep you full screen; `Alt+0`
brings the sidebar back. The `Alt` keys only apply inside the `cc` session. In any other tmux session
they behave as before. In Ghostty, add `macos-option-as-alt = left` to your
config. Left Option then works as `Alt`, and right Option still types `€`, `@`
and the rest.

## How it works

```
 Claude Code ──hooks──▶ ~/.local/state/cc-sidebar/events/<session>.json   (working / permission / finished)
 Claude Code ─────────▶ ~/.claude/sessions/<pid>.json                      (name, cwd, busy / idle)
 Claude Code ─────────▶ ~/.claude/projects/**/*.jsonl                      (token usage → $)
                               │
                               ▼
              cc-sidebar (Textual, left pane)  ◀──▶  tmux: swap-pane / join-pane / break-pane
              cc-ctl     (keybindings, popups)
```

- **Finding sessions.** Claude Code already keeps a file per running session in `~/.claude/sessions/`. Each is matched to its tmux pane by the process's tty.
- **Status.** The sidebar combines the busy/idle flag from that file with the plugin's latest hook event and the last time that session was on the stage while you were attached.
- **Spend** is calculated, not fetched. Every assistant message in every transcript since **UTC midnight** is priced at Anthropic's API list prices, including subagents, `claude -p` runs and closed sessions. It covers input, output, 5-minute and 1-hour cache writes, cache reads, fast mode and web searches. Messages written to the transcript more than once are counted once. Files are read incrementally, so a refresh takes milliseconds.

### What the $ number is and isn't

It only counts Claude Code on **this machine**. If your API key is also used by
scripts, evals or another laptop, the real spend is higher. Prices are in
[`cc_sidebar/cost.py`](cc_sidebar/cost.py); update them when they change.

## Settings

Set these as environment variables before running `cc`:

| Variable | Default | |
| --- | --- | --- |
| `CC_SIDEBAR_CAP` | `300` | daily cap in $ (`0` hides the bar and notifications) |
| `CC_SIDEBAR_WIDTH` | `34` | sidebar width in columns |
| `CC_SIDEBAR_SESSION` | `cc` | tmux session name |
| `CC_SIDEBAR_STATE` | `~/.local/state/cc-sidebar` | where events and sidebar state live |
| `CC_SIDEBAR_NO_ADOPT` | unset | set to skip pulling in detached tmux sessions |

## Limits

- Only live sessions are listed. After a reboot, `cc` starts empty; use `claude --resume` to bring sessions back.
- Claude sessions running in plain terminal windows (outside tmux) aren't shown.
- A rename from the sidebar waits until that session is idle with an empty prompt box, so it never types over a draft.

## Develop

```sh
uv run pytest           # cost math, status logic, prompt-box detection
uv run cc-ctl status    # what the sidebar sees, as text
```

Layout: [`cc_sidebar/app.py`](cc_sidebar/app.py) is the sidebar,
[`core.py`](cc_sidebar/core.py) the tmux moves, [`sessions.py`](cc_sidebar/sessions.py)
discovery and status, [`cost.py`](cc_sidebar/cost.py) spend, [`ctl.py`](cc_sidebar/ctl.py)
the CLI, [`bin/cc-start`](bin/cc-start) the launcher, and [`plugin/`](plugin) the Claude Code hooks.
