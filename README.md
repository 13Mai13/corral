# 🐓 corral

[![CI](https://github.com/13Mai13/corral/actions/workflows/ci.yml/badge.svg)](https://github.com/13Mai13/corral/actions/workflows/ci.yml)

**Round up all your coding agents in one farmyard.** corral is a tmux sidebar
that keeps every Claude Code session in one terminal window: who's busy pecking
away, who's clucking for your attention, and how much feed 🌽 they've eaten
today against your daily cap.

No more hunting through terminal tabs for the one agent that's been waiting on
you for twenty minutes. Everyone's in the corral. 🐓

![corral: four agents in the sidebar, one asking permission, allowed with y; a session closed and brought back with u](https://github.com/13Mai13/corral/raw/main/docs/demo.gif)

<sub>This is `corral --demo`: fake agents, no Claude Code needed. Rendered in CI from [`docs/demo.tape`](https://github.com/13Mai13/corral/blob/main/docs/demo.tape) (Actions → Demo GIF).</sub>

It's built on tmux, but you don't need to know tmux to use it. Each session lives
in its own hidden tmux window (its own little coop). Opening one swaps it onto
the stage, so the sidebar never moves.

## What it does

- **Every live session in one list**, in the order you started them, so session 3 stays session 3 until you move it (`Shift+J` / `Shift+K`).
- **Status at a glance**
  - 🟢 working: pecking away
  - 🔴 asking for permission: it's blocked until you answer (clucking loudly)
  - 🟠 quiet: still working, but nothing has moved for 10 minutes (`quiet 12m`). It may be stuck, or running something long; you get one notification
  - 🟡 done: it finished since you last looked
  - ⚪ idle: roosting

  The folder shows its git branch when it isn't `main`/`master`, and `*` for uncommitted changes, with how much changed: `shop:fix-login* 3f +40 −10` (files, new ones included; lines added and removed). A branch with an open pull request shows it first, with what it needs: `#12 ❌ shop:fix-cart` (❌ CI failing, 🔀 conflicts, ✋ changes requested, ✅ approved, ⏳ CI running, 📝 draft), checked with each GitHub check. `⚠` means another session works in the same checkout, so their agents may edit the same files; `n`, then `w`, gives a session its own worktree. Each row also says for how long: `working 3m`, `asks 40s`, `done 12m`, `idle 2h`. Waiting rows are highlighted, not moved.
- **Rename.** The name is Claude's own session name (the one `/resume` shows). Renaming from the sidebar runs `/rename` in the session once its prompt box is empty. Renaming with `/rename` inside Claude shows up in the sidebar. The terminal title follows whichever session is on stage.
- **Review the agent's code where you read it.** Put a comment on a line or block you want changed, starting with `TOAGENT:` (`# TOAGENT: use a dataclass here`, in any comment syntax). The session's row shows `💬 2`; `a` shows what will be sent and, on `y`, hands the comments to that agent, with the code they sit on, once its prompt is free. **They are never committed:** corral's plugin stops the agent from committing a marker line, and a git `pre-commit` hook in each repo with comments stops anyone's commit (a hook you already had still runs; repos that keep hooks elsewhere, like husky, are left alone and `corral doctor` says so; `corral uninstall` takes the hooks out).
- **Done or blocked in the background? You hear about it.** When an agent that isn't on the stage finishes, you get a desktop notification (`✅ api finished`). When one asks for permission, you hear about it right away, with what it asks (`🔴 api needs you · Claude needs your permission to use Bash`). The one on stage doesn't notify: you're watching it. With [`terminal-notifier`](https://github.com/julienXX/terminal-notifier) installed (`brew install terminal-notifier`), clicking a notification opens that session.
- **Today's spend.** The header shows `~$spent / $cap` (`~`: an estimate at API prices, not your bill; see below) with a bar that turns yellow at 70% and red at 90%. You get a macOS notification at 80% and 95%. Each row also shows that session's spend today.
- **New sessions.** `n` opens a picker of your recent Claude folders (plus the subfolders of `CORRAL_PROJECT_DIRS`). To go anywhere else, type a path (`~/…`, `/…`) or pick `📁 other folder…`: you get a prompt that completes folders with Tab, like a shell, and offers to create one that doesn't exist. Then give it a name, or let Claude pick one.
- **Recover closed sessions.** Nobody gets left outside the fence: press `u` (or `Alt+u` from anywhere) for a list of sessions that aren't running, newest first, with name, folder and when you last used them. Pick one and it's resumed where it left off (`claude --resume`, in its own folder). Type to filter.
- **Survives reboots.** corral remembers which sessions were open. If it starts empty (after a reboot, or after tmux was killed), it asks whether to reopen them. Say no and they stay at the top of the `u` list. A session that's already running somewhere is never started twice.
- **Picks up forgotten sessions, if you want.** The first time corral finds Claude sessions running in *detached* tmux sessions, it lists them and asks before moving them in. Say yes and it moves them in now and from then on; say no and it leaves them (`corral-ctl adopt` moves them in whenever you like). Panes where Claude has exited are left alone.
- **GitHub, without the browser tab.** 🔔 Every 15 minutes corral asks GitHub (through your `gh` login) for review requests, comments on your PRs and issues, and mentions. The count shows under the spend bar, and you get a desktop notification once per new bit of activity. `g` opens the list: `Enter` opens one in the browser, `Ctrl-O` shows a pull request's shape before you read its diff (changed lines by kind of file: source, tests, config, docs, agent notes like `CLAUDE.md`, generated files like lockfiles, then its files grouped the same way, then what people said, with bots like CI, coverage and previews counted but hidden; also `corral-ctl pr owner/repo 12`). `Ctrl-E` adds the agent's structural overview at the top: what the PR changes, how it's put together, where the risk is, what to read first. It runs your agent (`claude -p`) on the diff, without generated files, so it costs a model call; it only runs when you ask, and it's kept for that version of the PR, so `Ctrl-O` shows it after., and `Ctrl-S` starts a Claude session on it in your local clone of the repo. For a review request, you pick how it should review: `review`, `quick`, `deep`, `security` or `tests` (a file `~/.config/corral/prompts/<style>.md` replaces one or adds your own; it sets only the focus, never the rules). That session writes the comments it would post as drafts, never posting anything itself; `Ctrl-R` shows them, `e` edits them in your `$EDITOR`, and `p` posts them as one review after you confirm (also `corral-ctl drafts owner/repo 12`). If GitHub refuses one (say, a line outside the diff), you see why and the drafts stay. That session reads the PR or issue with `gh` and reports back, but never posts, pushes or approves without asking you.
- **Cleans up after itself.** 🧹 When Claude exits, its pane closes and the stage shows the next waiting session (or the most recently active one).

## Try it

```sh
uvx --from corral-agents corral --demo
```

The demo runs corral with four fake agents in a throwaway world: one working, one asking for
permission (open it and type `y`), one finished and waiting for you, one idle, plus closed
sessions to bring back with `u`. It needs tmux, but not Claude Code, and it never touches your
real sessions. Detach to leave (your tmux prefix, then `d`; `Ctrl-b d` by default) and everything is cleaned up.

## Install

Requires macOS (Linux should work, minus the notifications), tmux ≥ 3.2 and `jq` (Homebrew installs both for you), and optionally `fzf`, the [GitHub CLI](https://cli.github.com) (`gh`, for GitHub notifications) and `terminal-notifier` (to open a session by clicking its notification). The first way below uses [uv](https://docs.astral.sh/uv/).

```sh
uv tool install corral-agents
```

Or with Homebrew, which also installs tmux and jq:

```sh
brew tap 13Mai13/corral https://github.com/13Mai13/corral
brew install corral
```

Either way, that puts `corral` on your PATH. The first time you run `corral`, a short setup checks what it needs, offers to install what's missing (it asks before changing anything) and shows the keys. Run it again any time with `corral setup`; `corral doctor` only checks. Reporting a bug? `corral doctor --report` prints versions, every check and session counts, ready to paste into an issue, with no session names, folders or transcripts, and your home folder and username removed.

Install the Claude Code plugin. It's optional, but it's what makes "asking for
permission" show up as 🔴:

```sh
corral plugin install
```

(That runs `claude plugin marketplace add 13Mai13/corral` and `claude plugin install corral@corral`.)
The plugin only affects Claude sessions started after you install it; `corral plugin status`
lists the ones that aren't reporting yet, and `corral plugin update` gets the latest version.

To update: `uv tool upgrade corral-agents`, then run `corral` again (it re-applies the keys).

<details>
<summary>From a git clone (for hacking on it)</summary>

```sh
git clone https://github.com/13Mai13/corral.git
cd corral && uv sync
alias corral="$PWD/bin/corral"    # runs .venv/bin/corral, syncing first if needed
claude plugin marketplace add "$PWD"
claude plugin install corral@corral
```

</details>

### Uninstall

```sh
corral uninstall          # shows what it will do and asks first
uv tool uninstall corral-agents
```

Running agents are moved to a plain tmux session (`tmux attach -t claude`) first, so nothing stops.
`--keep-plugin` and `--keep-state` keep those parts.

## Use

Open a terminal and run `corral` (or your alias). Run it again from any terminal and it reattaches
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
| `Tab` / `Shift+Tab` | next / previous session waiting for you: whoever has waited longest first |
| `b` | back to the previous session |
| `Shift+R` | restart the agent (asks first): it stops and resumes the same conversation, in the same place |
| `d` | compact rows (one line per session: number, icon, name, state) or expanded; remembered |
| `t` | a one-line note on the session, shown under its row; `#words` in it are tags, and `/` finds them (`/#blocked`) |
| `a` | send this session's `TOAGENT:` review comments to its agent (shows them first) |
| `Shift+D` | do not disturb for an hour (`🔕 quiet until 15:30`), or end it. Nothing is lost: what happened meanwhile comes as one notification when it ends. `corral-ctl dnd 30` / `dnd off` from a script |
| `<` `>` | narrower / wider sidebar. Dragging the border with the mouse works too; corral keeps the width you choose, also after the terminal resizes |
| `m` | mark the session (`✓`); with marks, `x` closes and `Shift+R` restarts all of them after one question; `Esc` clears the marks |
| `c` | clone: a new agent in the same folder, named after this one (`api fix 2`) |
| `s` | pin the session to the top (📌), or unpin it; pinned ones are 1, 2… so `Alt+1` reaches them |
| `Shift+S` | sort: your order → needs you first → recent first → spend first (pinned stay on top; numbers stay with their session). "Needs you first" is the attention queue: whoever has waited longest at the top, asking or done alike |
| `Shift+F` | filter: who needs you → working → idle and done → all (the legend line shows the filter) |
| `Shift+G` | group sessions by folder (on/off); `Space` on a folder header folds or unfolds it |
| `v` | preview the selected session's screen (live) without putting it on stage |
| `e` | what the session changed: its branch since it left the default branch, uncommitted edits and new files. First by kind of file, then the diff (through `delta` if you have it). It only reads: nothing is staged or changed |
| `Shift+W` | the worktrees corral made for this session's repo, with what keeps each (a session in it, uncommitted changes). Pick a finished one to remove it after confirming: its branch, and everything committed on it, stays. Never forced |
| `n` | new session: pick a folder and a name. In a git repo, `w` starts it in a new worktree on its own branch (`<repo>.worktrees/<name>`), and `b` in a worktree on a branch you pick (yours, newest first, or a remote one), so agents working on the same repo never edit the same files |
| `u` | your sessions: running ones first (`Enter` opens one), then closed ones (`Enter` resumes one) |
| `Shift+U` | usage: the last 14 days, 8 weeks and 6 months, then the last 30 days by project and by model, from your transcripts (estimated $ and tokens, or tokens only, following `[cost] show`); also `corral-ctl usage` |
| `g` | GitHub: review requests, comments, mentions |
| `p` | your open pull requests, what needs doing first: ❌ CI failing, 🔀 conflicts, ✋ changes requested, ✅ approved, ⏳ CI running, 📝 draft. Enter opens one. You also get a notification when one's CI fails or passes, or it's approved or gets changes requested |
| `r` | rename |
| `x` | close (asks; only `y` confirms, so a stray `Enter` can't) |
| `Shift+Q` | stop corral (asks first). Every agent keeps running in a plain tmux session `claude`; `corral stop` does the same from a shell, and starting corral again brings them back in |
| `/` | find by name or folder as you type. `Enter` keeps it, `Esc` undoes it |
| `;` | command palette: type a few letters of any action (`pin`, `restart`…) and press Enter; each entry shows its key |
| `?` | help |

Anywhere in corral, one modifier (`Alt`) plus a thumb or home-row key:

| Key | Does |
| --- | --- |
| `Alt+Space` | sidebar ⇄ stage |
| `Alt+Tab` | next session waiting for you, longest waiting first |
| `Alt+.` / `Alt+,` | next / previous session on the stage |
| `Alt+z` | full screen on/off for the session on stage |
| `Alt+u` | recover a closed session |
| `Alt+g` | GitHub list |
| `Alt+1` … `Alt+9` | open session N (if numbers are on a layer you use) |

These skip the `Alt` keys Claude's own prompt uses (`Alt+b`/`Alt+f`/`Alt+d` word moves,
`Alt+Enter` newline). In full screen, `Alt+Tab`, `Alt+.`/`Alt+,` and `Alt+1`…`9` keep you
full screen, and `Alt+Space` brings the sidebar back. The `Alt` keys only apply inside the corral
session. In any other tmux session they behave as before: if your own `~/.tmux.conf` binds one of them, that binding still works there, and `corral uninstall` puts it back. On macOS, your terminal has to send
Option as `Alt`; see [Terminals](#terminals).

### Your own keys

Put the keys you want in `~/.config/corral/keys.toml` (or `$XDG_CONFIG_HOME/corral/keys.toml`),
then restart corral. Name an action and give it a key or a list of keys. Those replace the
action's own keys, and everything you don't name keeps its default:

```toml
[sidebar]
pin = "w"
kill = ["X", "delete"]

[global]            # tmux key names: M- is Alt
zoom = "M-m"
```

Sidebar actions: `down`, `up`, `move_down`, `move_up`, `open`, `open_full`, `next_waiting`,
`prev_waiting`, `back`, `new`, `rename`, `kill`, `recover`, `usage`, `github`, `my_prs`, `preview`, `changes`, `worktrees`, `group`, `pin`,
`filter`, `sort`, `restart`, `clone`, `mark`, `note`, `review`, `quit`, `quiet`, `density`, `wider`, `narrower`, `palette`, `search`, `help`, `cancel`.
Global actions: `toggle`, `next-waiting`, `next`, `previous`, `zoom`, `sessions`, `github`.

If a key you pick already belonged to another action, it moves to yours. `corral doctor` lists
anything it couldn't use (an unknown action, a key that moved, a file that doesn't parse).

### Counts in your tmux status bar

`corral-ctl status --short` prints one line of counts, like `🔴1 🟡2 🟢3` (asking, done and
waiting for you, working; 🟠 may be stuck), or nothing when no one needs you. Put it in any
tmux status line, so you see it in other tmux sessions too. In `~/.tmux.conf`:

```tmux
set -g status-right "#(corral-ctl status --short) %H:%M"
set -g status-interval 5
```

### Terminals

corral runs inside tmux, so the terminal mostly doesn't matter. Two things do:

- **The `Alt` keys.** On macOS, the terminal has to send Option as `Alt` (Meta). Set it for the
  *left* Option key only, so right Option still types `€`, `@` and the rest. On Linux, `Alt`
  usually works as is.
- **Emoji.** The status icons (🟢 🟡 🔴 ⚪) need a font with emoji, which most systems have.

| Terminal (macOS) | Setting for left Option as Alt | Tested with corral |
| --- | --- | --- |
| Ghostty | `macos-option-as-alt = left` in the config (`corral doctor` checks it) | ✅ |
| iTerm2 | Settings → Profiles → Keys → *Left Option key*: **Esc+** | not yet |
| Terminal.app | Settings → Profiles → Keyboard → *Use Option as Meta key* (both Option keys) | not yet |
| kitty | `macos_option_as_alt left` in `kitty.conf` | not yet |
| WezTerm | `config.send_composed_key_when_left_alt_is_pressed = false` | not yet |
| Alacritty | `option_as_alt = "OnlyLeft"` under `[window]` | not yet |

"Not yet" means that's the terminal's own setting for it, but nobody has checked it with corral.
If you use one of them, an issue or pull request saying it works (or doesn't) is very welcome.

## How it works

```
 Claude Code ──hooks──▶ ~/.local/state/corral/events/<session>.json   (working + current step / permission / finished)
 Claude Code ─────────▶ ~/.claude/sessions/<pid>.json                      (name, cwd, busy / idle)
 Claude Code ─────────▶ ~/.claude/projects/**/*.jsonl                      (token usage → $)
 gh api notifications ─▶ ~/.local/state/corral/ui.json  (every 15 min)    (reviews, comments, mentions)
                               │
                               ▼
              corral-sidebar (Textual, left pane)  ◀──▶  tmux: swap-pane / join-pane / break-pane
              corral-ctl     (keybindings, popups)
```

- **Finding sessions.** Claude Code already keeps a file per running session in `~/.claude/sessions/`. Each is matched to its tmux pane by the process's tty.
- **What it's doing.** For each tool step, the hook records the tool and a short detail (the command, file or pattern, cut to 120 characters) in that same file, so a working row can say `Bash pytest -x` or `Edit app.py`. It stays on your machine, and each session keeps only its latest event.
- **Status.** The sidebar combines the busy/idle flag from that file with the plugin's latest hook event and the last time that session was on the stage while you were attached.
- **Spend** is calculated, not fetched. Every assistant message in every transcript since **UTC midnight** is priced at Anthropic's API list prices, including subagents, `claude -p` runs and closed sessions. It covers input, output, 5-minute and 1-hour cache writes, cache reads, fast mode and web searches. Messages written to the transcript more than once are counted once. Files are read incrementally, so a refresh takes milliseconds.

### What corral reads, stores and sends

Everything stays on your machine, except the GitHub check you can turn off.

**Reads** (never writes):
- `~/.claude/sessions/` (which Claude sessions run, their folder, name and status), `~/.claude/projects/` (transcripts: the title, when there was activity, and token counts for the spend; no message text is kept) and `~/.claude/history.jsonl` (recent folders, for the new-session picker). `CLAUDE_CONFIG_DIR` moves these.
- `~/.config/corral/keys.toml` and `config.toml`, if you made them.
- A pane's screen (tmux capture), only to show a preview (`v`) and to check that a prompt is empty before renaming. Not stored.

**Stores**, in `~/.local/state/corral/` (`CORRAL_STATE` moves it):
- `ui.json`: the sidebar's state: order, pins, notes, names you gave, filters, when you last looked at each session, held notifications, and the GitHub items it found (titles and links).
- `events/`: the latest hook event per session, from the plugin: which event, the tool's name, and the first 120 characters of what it runs or touches (a command, a file path). Deleted when the session ends.
- `crash.log` when something breaks, and `debug.jsonl` only with `CORRAL_DEBUG=1`.

**Sends**: nothing, except `gh api notifications` through your own `gh` login every 15 minutes when GitHub notifications are on (`CORRAL_GH_POLL=0` turns them off), plus marking an item read if you set `CORRAL_GH_MARK_READ`. Desktop notifications are local. No telemetry, no analytics.

### What the $ number is and isn't

It only counts Claude Code on **this machine**. If your API key is also used by
scripts, evals or another laptop, the real spend is higher. Prices are in
[`corral/cost.py`](https://github.com/13Mai13/corral/blob/main/corral/cost.py); update them when they change.

It's an **estimate at API list prices**, hence the `~`: on a Claude subscription you don't pay per
token, so it's what the same work would cost on the API, not your bill. To see tokens instead, or
nothing at all (no amount, no bar, no per-row amounts, no spend notifications), set it in
`config.toml`:

```toml
[cost]
show = "tokens"          # or "none"; the default is "dollars"
```

## Settings

Set these as environment variables before running `corral`:

| Variable | Default | |
| --- | --- | --- |
| `CORRAL_CAP` | `300` | daily cap in $ (`0` hides the bar and notifications) |
| `CORRAL_WIDTH` | `34` | sidebar width in columns |
| `CORRAL_SESSION` | `corral` | tmux session name |
| `CORRAL_STATE` | `~/.local/state/corral` | where events and sidebar state live |
| `CORRAL_DEBUG` | unset | set to `1` to log every tmux command corral runs and every session file it skips (and why) to `debug.jsonl` in the state folder. Local only; capped at 5 MB |
| `CORRAL_NO_ADOPT` | unset | set to never move in agents from detached tmux sessions, and never ask |
| `CORRAL_GH_POLL` | `900` | seconds between GitHub checks (`0` turns them off; also off without `gh`) |
| `CORRAL_GH_REPOS` | unset | only these repos, comma-separated, wildcards allowed (e.g. `me/corral,my-org/*`) |
| `CORRAL_GH_MARK_READ` | unset | set to `1` to also mark an item read on GitHub when you open it from corral |
| `CORRAL_PROJECT_DIRS` | unset | folders whose subfolders the new-session picker lists, `:`-separated (e.g. `~/code:~/work`) |

### Notifications and agents (`config.toml`)

Choose which notifications you get in `~/.config/corral/config.toml` (or
`$XDG_CONFIG_HOME/corral/config.toml`), then restart corral. Everything is on by default:

```toml
[notifications]
finished = true          # an agent in the background finished
permission = true        # an agent in the background asks for permission
github = true            # new GitHub activity
spend = true             # today's spend reached 80% / 95% of the cap
stuck = true             # an agent may be stuck (see [agents])
sound = "Submarine"      # any macOS sound (Glass, Ping, Pop…); "" for silent
mute = ["~/scratch"]     # agents in these folders (and below) never notify

[agents]
stuck_after = 10         # minutes working with no activity before "may be stuck"; 0: off

[review]
marker = "TOAGENT:"      # in a code comment: a review comment for the session's agent
```

`corral doctor` lists anything in the file it couldn't use.

## Fences (limits)

- Only live sessions are listed. Closed ones are behind `u`.
- Claude sessions running in plain terminal windows (outside tmux) aren't shown.
- A rename from the sidebar waits until that session is idle with an empty prompt box, so it never types over a draft.

## Develop

```sh
uv sync
uv run pytest -n 6               # everything, in parallel (about 1.5 minutes)
uv run pytest tests/unit         # pure logic, milliseconds
uv run ruff check . && uv run ruff format .
```

The tests come in three layers:

| Layer | What it drives | Catches |
| --- | --- | --- |
| `tests/unit` | pure functions: status logic, cost, keys, parsing, doctor checks | logic and edge cases |
| `tests/integration` | `corral.core` and the `corral` / `corral-ctl` commands on a real tmux server, with fake agents | pane moves, discovery, ordering, resume, restore, uninstall, wiring |
| `tests/e2e` | the real sidebar in a tmux pane, driven by keystrokes | user flows: open, reorder, close and recover, restore after a reboot, crash recovery, GitHub badge |

Every test runs in a throwaway world: its own Claude config folder, corral state folder and
tmux server (`tests/conftest.py` sets these before corral is imported), with no `~/.tmux.conf`,
`SHELL=/bin/sh`, and a stub `claude` that refuses to run. Outside tools are faked at the
boundary: `corral/fakeagent.py` stands in for Claude Code (it registers a session, writes a
transcript and hook events, draws a prompt box, and reacts to typed tasks, `/ask` and `/rename`),
and the tests also bring fake `fzf`, `gh` and `claude plugin` commands. Your real sessions are
never touched. Integration and e2e tests need tmux and are skipped without it.

When adding a feature, write the failing test first. When adding a test for behaviour that
already exists, break the code on purpose and check that the test fails.

`uv run corral-ctl status` prints what the sidebar sees, as text.

Layout: [`app.py`](https://github.com/13Mai13/corral/blob/main/corral/app.py) is the sidebar, [`core.py`](https://github.com/13Mai13/corral/blob/main/corral/core.py) the tmux moves,
[`sessions.py`](https://github.com/13Mai13/corral/blob/main/corral/sessions.py) discovery and status, [`recover.py`](https://github.com/13Mai13/corral/blob/main/corral/recover.py) closed
sessions and the last open set, [`cost.py`](https://github.com/13Mai13/corral/blob/main/corral/cost.py) spend, [`github.py`](https://github.com/13Mai13/corral/blob/main/corral/github.py)
GitHub notifications, [`keys.py`](https://github.com/13Mai13/corral/blob/main/corral/keys.py) the sidebar keymap, [`launch.py`](https://github.com/13Mai13/corral/blob/main/corral/launch.py)
the `corral` command, [`ctl.py`](https://github.com/13Mai13/corral/blob/main/corral/ctl.py) the commands tmux keys and popups call,
[`doctor.py`](https://github.com/13Mai13/corral/blob/main/corral/doctor.py), [`setup.py`](https://github.com/13Mai13/corral/blob/main/corral/setup.py), [`plugin.py`](https://github.com/13Mai13/corral/blob/main/corral/plugin.py) and
[`uninstall.py`](https://github.com/13Mai13/corral/blob/main/corral/uninstall.py) the subcommands, [`friendly.py`](https://github.com/13Mai13/corral/blob/main/corral/friendly.py) crash
handling, [`fakeagent.py`](https://github.com/13Mai13/corral/blob/main/corral/fakeagent.py) the Claude stand-in, and [`plugin/`](https://github.com/13Mai13/corral/tree/main/plugin) the
Claude Code hooks.

### Releasing

1. Set the new version in `pyproject.toml`, `plugin/.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json` (a test keeps them equal), and run `uv run python scripts/changelog.py release x.y.z`: it moves the `Unreleased` entries and the files in [`changes/`](https://github.com/13Mai13/corral/tree/main/changes) into `## [x.y.z]` in `CHANGELOG.md` (`preview` shows it first).
2. Merge that, then tag `main`: `git tag vX.Y.Z && git push origin vX.Y.Z`.
3. The [Release workflow](https://github.com/13Mai13/corral/actions/workflows/release.yml) runs the tests, builds, installs that exact package on a clean machine and runs it, then **waits for a maintainer to approve** the `pypi` environment before uploading to PyPI, and creates the GitHub release.
4. Once it's on PyPI, update the Homebrew formula: `uv run python scripts/update_formula.py`, then open a PR. The [Homebrew workflow](https://github.com/13Mai13/corral/actions/workflows/homebrew.yml) installs from it and runs corral.

"Run workflow" on the Release workflow is a dry run: everything except the upload. Publishing uses PyPI trusted publishing, so no token is stored anywhere.

## License

[MIT](https://github.com/13Mai13/corral/blob/main/LICENSE). Happy herding! 🐓
