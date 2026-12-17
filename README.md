# agent-multiplexer

[![CI](https://github.com/13Mai13/agent-multiplexer/actions/workflows/ci.yml/badge.svg)](https://github.com/13Mai13/agent-multiplexer/actions/workflows/ci.yml)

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
│ ␣ open  f full  n new  u recover │ ─────────────────────────────────────────── │
└──────────────────────────────────┴─────────────────────────────────────────────┘
```

It's built on tmux, but you don't need to know tmux to use it. Each session runs
in its own hidden tmux window. Opening one swaps it onto the stage, so the
sidebar never moves.

## What it does

- **Every live session in one list**, in the order you started them, so session 3 stays session 3 until you move it (`Shift+J` / `Shift+K`).
- **Status at a glance**
  - 🟢 working
  - 🟡 waiting for you: it finished since you last looked, or it's asking for permission
  - ⚪ idle

  Waiting rows are highlighted, not moved.
- **Rename.** The name is Claude's own session name (the one `/resume` shows). Renaming from the sidebar runs `/rename` in the session once its prompt box is empty. Renaming with `/rename` inside Claude shows up in the sidebar. The terminal title follows whichever session is on stage.
- **Today's spend.** The header shows `$spent / $cap` with a bar that turns yellow at 70% and red at 90%. You get a macOS notification at 80% and 95%. Each row also shows that session's spend today.
- **New sessions.** `n` opens a picker of your recent Claude folders (plus the subfolders of `CC_SIDEBAR_PROJECT_DIRS`). To go anywhere else, type a path (`~/…`, `/…`) or pick `📁 other folder…`: you get a prompt that completes folders with Tab, like a shell, and offers to create one that doesn't exist. Then give it a name, or let Claude pick one.
- **Recover closed sessions.** `u` (or `Alt+u` from anywhere) lists sessions that aren't running, newest first, with name, folder and when you last used them. Pick one and it's resumed where it left off (`claude --resume`, in its own folder). Type to filter.
- **Survives reboots.** `cc` remembers which sessions were open. If it starts empty (after a reboot, or after tmux was killed), it asks whether to reopen them. Say no and they stay at the top of the `u` list. A session that's already running somewhere is never started twice.
- **Picks up forgotten sessions.** On start, Claude panes left running in *detached* tmux sessions are moved in. Panes where Claude has exited are left alone.
- **Cleans up after itself.** When Claude exits, its pane closes and the stage shows the next waiting session (or the most recently active one).

## Install

Requires macOS (Linux should work, minus the notifications), tmux ≥ 3.2, [uv](https://docs.astral.sh/uv/), `jq`, and optionally `fzf`.

```sh
uv tool install git+https://github.com/13Mai13/agent-multiplexer
```

That puts `agent-mux` on your PATH. For a shorter name, add an alias such as
`alias cc=agent-mux` (don't put a *file* named `cc` on your PATH: that's the C compiler).

Install the Claude Code plugin. It's optional, but it's what makes "asking for
permission" show up as 🟡:

```sh
claude plugin marketplace add 13Mai13/agent-multiplexer
claude plugin install agent-multiplexer@agent-multiplexer
```

The plugin only affects Claude sessions started after you install it.

To update: `uv tool upgrade agent-multiplexer`, then run `agent-mux` again (it re-applies the keys).

<details>
<summary>From a git clone (for hacking on it)</summary>

```sh
git clone https://github.com/13Mai13/agent-multiplexer.git
cd agent-multiplexer && uv sync
alias cc="$PWD/bin/cc-start"        # runs .venv/bin/agent-mux, syncing first if needed
claude plugin marketplace add "$PWD"
claude plugin install agent-multiplexer@agent-multiplexer
```

</details>

## Use

Open a terminal and run `agent-mux` (or your alias). Run it again from any terminal and it reattaches
to the same window.

The keys are laid out for a small split keyboard (a Corne or similar). Every action
is one press on the base layer: home row, thumbs and a few letters. There are no
chords, counts, number-row keys or F-keys. Arrows work too, if you have them on a layer.
`?` shows every key.

| Key | Does |
| --- | --- |
| `j` / `k`, arrows, mouse | move |
| `Shift+J` / `Shift+K` (or `Shift`+arrows) | move the session down / up the list. The order sticks: `Alt+1`…`9` follow it, and it survives restarts |
| `Space`, `Enter`, click | open the session on the stage |
| `f` | open it full screen (sidebar hidden) |
| `Tab` / `Shift+Tab` | next / previous session waiting for you |
| `b` | back to the previous session |
| `n` | new session |
| `u` | recover a closed session |
| `r` | rename |
| `x` | close (asks; only `y` confirms, so a stray `Enter` can't) |
| `/` | find by name or folder as you type. `Enter` keeps it, `Esc` undoes it |
| `?` | help |

Anywhere in `cc`, one modifier (`Alt`) plus a thumb or home-row key:

| Key | Does |
| --- | --- |
| `Alt+Space` | sidebar ⇄ stage |
| `Alt+Tab` | next session waiting for you |
| `Alt+.` / `Alt+,` | next / previous session on the stage |
| `Alt+z` | full screen on/off for the session on stage |
| `Alt+u` | recover a closed session |
| `Alt+1` … `Alt+9` | open session N (if numbers are on a layer you use) |

These skip the `Alt` keys Claude's own prompt uses (`Alt+b`/`Alt+f`/`Alt+d` word moves,
`Alt+Enter` newline). In full screen, `Alt+Tab`, `Alt+.`/`Alt+,` and `Alt+1`…`9` keep you
full screen, and `Alt+Space` brings the sidebar back. The `Alt` keys only apply inside the `cc`
session. In any other tmux session they behave as before. In Ghostty, add
`macos-option-as-alt = left` to your config. Left Option then works as `Alt`, and right
Option still types `€`, `@` and the rest.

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

Set these as environment variables before running `agent-mux`:

| Variable | Default | |
| --- | --- | --- |
| `CC_SIDEBAR_CAP` | `300` | daily cap in $ (`0` hides the bar and notifications) |
| `CC_SIDEBAR_WIDTH` | `34` | sidebar width in columns |
| `CC_SIDEBAR_SESSION` | `cc` | tmux session name |
| `CC_SIDEBAR_STATE` | `~/.local/state/cc-sidebar` | where events and sidebar state live |
| `CC_SIDEBAR_NO_ADOPT` | unset | set to skip pulling in detached tmux sessions |
| `CC_SIDEBAR_PROJECT_DIRS` | unset | folders whose subfolders the new-session picker lists, `:`-separated (e.g. `~/code:~/work`) |

## Limits

- Only live sessions are listed. Closed ones are behind `u`.
- Claude sessions running in plain terminal windows (outside tmux) aren't shown.
- A rename from the sidebar waits until that session is idle with an empty prompt box, so it never types over a draft.

## Develop

```sh
uv run pytest           # cost math, status logic, prompt-box detection, recovery
uv run ruff check . && uv run ruff format .   # lint and format (CI checks both)
uv run cc-ctl status    # what the sidebar sees, as text
```

Layout: [`cc_sidebar/app.py`](cc_sidebar/app.py) is the sidebar,
[`core.py`](cc_sidebar/core.py) the tmux moves, [`sessions.py`](cc_sidebar/sessions.py)
discovery and status, [`recover.py`](cc_sidebar/recover.py) closed sessions and the last open set, [`keys.py`](cc_sidebar/keys.py) the sidebar keymap, [`cost.py`](cc_sidebar/cost.py) spend, [`ctl.py`](cc_sidebar/ctl.py)
the CLI, [`launch.py`](cc_sidebar/launch.py) the `agent-mux` launcher (tmux session and keys), [`bin/cc-start`](bin/cc-start) a wrapper for git clones, and [`plugin/`](plugin) the Claude Code hooks.

## License

[MIT](LICENSE)
