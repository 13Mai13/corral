# Changelog

All notable changes to corral. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

## [0.3.0] - 2026-12-30

### Added

- **An attention queue:** `Tab` / `Alt+Tab` now go to whoever has waited longest (asking for permission or done alike), then the next, round again; `Shift+Tab` goes back. The "needs you first" sort (`Shift+S`) shows the same queue as a list.
- **Click a notification to open that session:** with `terminal-notifier` installed, clicking an agent's notification puts it on the stage, focused, and brings your terminal forward. Without it, notifications work as before; `corral doctor` suggests it.
- **A notification when a background agent asks for permission:** `🔴 api needs you`, with the agent's own question (`Claude needs your permission to use Bash`), once per request.
- **A notification when a background agent finishes:** `✅ api finished`, once, when an agent that isn't on the stage goes from working to waiting for you.
- **Resizable sidebar (`<` `>`):** narrower or wider by two columns, or drag the border with the mouse. The width is remembered, and a terminal resize no longer snaps it back to the default.
- **Compact rows (`d`):** one line per session (number, icon, name, `idle 3m`), twice as many on screen; `d` again for the full rows. Remembered.
- **Your own keys:** `~/.config/corral/keys.toml` changes any sidebar or global key (`pin = "w"`, `zoom = "M-m"`). Keys you don't name keep their defaults, and `corral doctor` reports unknown actions, keys that moved to another action, and a file that doesn't parse.
- **Command palette (`;`):** find and run any sidebar action by typing a few letters; each entry shows its key, so you learn them as you go.
- **One list of all your sessions (`u`):** running ones first (`● running`; Enter puts it on stage), then everything open last time, then closed ones (Enter resumes it).
- **Notes and tags (`t`):** a one-line note on a session, shown under its row (`📝 design review #blocked`). `#words` are tags, and `/` find searches notes, so `/#blocked` finds every blocked session. Kept across restarts.
- **Bulk actions (`m`):** mark sessions with `m` (`✓`), then `x` closes or `Shift+R` restarts all of them after one question. `Esc` clears the marks.
- **Restart an agent (`Shift+R`):** for one that's stuck. It asks first, waits for the old process to exit, then resumes the same conversation in the same folder and place (on stage if it was). It never runs two copies of one conversation: if the old one won't stop, it isn't restarted.
- **Clone a session (`c`):** a new agent in the same folder with the same agent command, named after the original (`api fix 2`, `api fix 3`…). A fresh conversation, not a copy.
- **Sort modes (`Shift+S`):** needs you first, most recent activity, highest spend, or your own order. Pinned sessions stay on top, numbers stay with their session, and the legend line shows the sort.
- **Status filters (`Shift+F`):** show only who needs you, who's working, or who's idle or done. The legend line shows the filter (`showing: needs you · 2 of 9 · F`), so a filtered list never looks like everything. Numbers don't change.
- **Pin sessions (`s`):** pinned sessions go to the top with 📌 (in their own group when grouped), and take the first numbers, so `Alt+1` always reaches your first pinned session. Remembered across restarts.
- **CONTRIBUTING.md:** setup, the three test layers and the isolated test world, how to write tests here, pull requests, and how to report a security problem privately.
- **SECURITY.md:** how to report a vulnerability privately (first reply within a week), and what corral trusts and doesn't.
- **Terminals** section in the README: the Option-as-Alt setting per macOS terminal, and which are tested.
- **What corral reads, stores and sends**, in the README: the Claude files it reads, what it keeps in its state folder (including the first 120 characters of a tool's command from the hooks), and that the only thing that leaves your machine is the optional GitHub check.
- **Debug log (`CORRAL_DEBUG=1`):** every tmux command corral runs (with its result) and every session file it skips, and why, as JSON lines in `~/.local/state/corral/debug.jsonl`. Local only, capped at 5 MB. For when a session doesn't show up or a pane ends up in the wrong place.
- **The header says when status can't be trusted:** `⚠ no 'asks' status: no plugin` (or `jq missing`, `plugin off`), or `⚠ 2 not reporting status` for working sessions whose hooks send nothing (started before the plugin was installed). `corral doctor` has the fix.
- **Do not disturb (`Shift+D`):** silences notifications for an hour (`🔕 quiet until 15:30` in the header), or ends it. Nothing is lost: what happened meanwhile arrives as one summary when it ends. `corral-ctl dnd 30` / `corral-ctl dnd off` work from scripts too.
- **`corral doctor --report`:** versions, every check and session counts as a markdown block to paste into a GitHub issue. No session names, folders or transcripts; your home folder and username are removed.
- **Your open PRs at a glance (`p`):** each with what needs doing first (❌ CI failing, 🔀 conflicts, ✋ changes requested, ✅ approved, ⏳ CI running, 📝 draft); Enter opens it. A notification when one's CI fails or passes, or it's approved or gets changes requested, once per change.
- **Choose your notifications** in `~/.config/corral/config.toml`: turn off finished, permission, GitHub or spend notifications, change or silence the sound, and mute folders whose agents should never notify. `corral doctor` reports anything it can't use.
- **The PR overview shows what people said:** comments and reviews from people, oldest first, under the files. Bots (CI, coverage, previews, `[bot]` accounts) are counted but hidden, and empty "commented" reviews (inline comments only) are left out.
- **Review comments drafted for you, posted on your yes (`Ctrl-R` in the GitHub list):** a review session started with `Ctrl-S` writes the comments it would post to a drafts file instead of posting. `Ctrl-R` shows them, `e` edits them, and `p` posts them as one review after you confirm. If GitHub refuses, you see why and the drafts stay.
- **The agent's overview of a PR (`Ctrl-E` in the GitHub list, or `corral-ctl pr --explain`):** a structural orientation, not a nitpick list: what it changes, how it's put together, where the risk is, what to read first. It runs your agent on the diff (generated files left out), only when you ask, and is kept per head commit, so you pay once per version of the PR and `Ctrl-O` shows it after.
- **A PR's shape before its diff (`Ctrl-O` in the GitHub list, or `corral-ctl pr owner/repo 12`):** changed lines by kind of file (source, tests, config, docs, agent notes like `CLAUDE.md`, generated files like lockfiles), then the files grouped the same way, most attention first. A 900-line lockfile no longer hides a 40-line change.
- **Review comments for the agent, in the code (`a`):** write `# TOAGENT: what you want` on a line or block (any comment syntax; the marker is set in `config.toml`). The row shows `💬 2`, and `a` sends them, with the code they sit on, to that session's agent. They are never committed: corral's plugin blocks the agent's commits while a marker line is in its changes, and a git pre-commit hook in each repo with comments refuses anyone's (your existing hook still runs; `corral uninstall` removes it).
- **Review styles (`Ctrl-S` on a review request):** choose how the session reviews: `review`, `quick`, `deep`, `security` or `tests`. A file in `~/.config/corral/prompts/<style>.md` replaces a built-in style or adds your own. A style sets only the focus: drafting instead of posting stays corral's rule.
- **Stop corral without stopping agents (`Shift+Q`, `corral stop`):** asks first, then moves every running agent to a plain tmux session `claude` and closes corral. Start corral again to bring them back in.
- **Counts for your tmux status bar:** `corral-ctl status --short` prints `🔴1 🟡2 🟢3` (asking, done, working; 🟠 may be stuck), or nothing when no one needs you. Put `#(corral-ctl status --short)` in any tmux status line; the README shows how.
- **Agents that may be stuck:** a working agent with no activity for 10 minutes turns 🟠 (`quiet 12m`) and sends one notification. Set the minutes, or `0` to turn it off, with `stuck_after` under `[agents]` in `config.toml`; `stuck = false` under `[notifications]` keeps the flag but not the notification.

### Changed

- **corral asks before moving in agents from other tmux sessions:** the first time it finds some in detached tmux sessions, it lists them and asks. Yes moves them in now and from then on; no leaves them, and `corral-ctl adopt` moves them in when you want. If you used corral before, nothing changes: it keeps moving them in.

### Fixed

- **Renaming from the sidebar (`r`) works again.** The prompt opened but never received your typing (broken since 0.1.0; `/rename` inside Claude always worked).
- Corral keeps the five most recent distinct damaged copies of `ui.json` byte for byte in `ui.json.broken` and numbered backups. If reading or backing up fails, it continues with default sidebar settings and logs the error once until it changes or a read succeeds. (thanks @Lazarus-coder)
- **No duplicate notifications:** one event (a finish, a permission request, an agent going quiet) notifies once, even if its state flickers. A sidebar restart neither repeats an event nor misses one that happened while it was restarting.
- **corral repairs hand-made tmux changes:** run `corral` again after closing the sidebar pane (or the whole main window) by hand and the sidebar comes back. A pane split into the main window by hand moves to its own window instead of squeezing the stage. Nothing is closed.
- **A switch made at the same moment as the sidebar's look is no longer undone:** pressing `Alt+N` or `Alt+Tab` (or clicking a notification) just as the sidebar was filling the stage could swap the placeholder back over the session you opened. Pane moves now happen one at a time across corral's processes, each on what's there right then.
- **A reused process id no longer shows a ghost session:** a session file whose process is gone, but whose pid now belongs to a newer, unrelated process, is ignored.
- **Your own Alt key bindings keep working:** if your `~/.tmux.conf` binds a key corral uses (like `Alt+Space`), it still does your thing outside the corral session, and `corral uninstall` restores it. Before, corral replaced it. Tested with other prefix, index, mouse and status settings too.

## [0.2.0] - 2026-12-25

### Added

- **Group by folder:** `Shift+G` groups sessions under folder headers (`▾ shop · 2`); `Space` on a header folds it. A folded header still counts who needs you (`▸ shop · 2 · 1 needs you`), and `Tab` unfolds a group to reach them. Remembered across restarts.
- **`v` previews a session:** its screen in a popup, refreshed every second, without changing the stage. Any key closes it.

### Changed

- **Rows show the git branch and uncommitted changes:** `shop:fix-login*` (the branch only when it isn't main/master). git is asked in the background, at most every 10 seconds per folder, so a slow repo never freezes the sidebar.
- **A working row says what the agent is doing:** `working 3m · Bash pytest -x`, `working 1m · Edit app.py`. The plugin now records each tool step's tool and a short detail (kept locally); update it with `corral plugin update`.
- **Each row says its state and for how long:** `working 3m`, `asks 40s`, `done 12m`, `idle 2h`. Working time counts from the start of the task.
- **A permission request is 🔴**, so it stands out from a finished task (🟡): the agent is blocked until you answer. The legend reads `🟢 work 🟡 done 🔴 asks ⚪ idle`.

## [0.1.1] - 2026-12-25

### Security

- **Desktop notifications no longer build an AppleScript from their text.** GitHub notification texts include PR and issue titles, which anyone can write; a crafted title could run commands on macOS when its notification was shown. The text is now passed as plain arguments. Affects 0.1.0 with GitHub notifications on (the default when `gh` is logged in).

### Fixed

- Session names with `[` `]` (like `[WIP] fix login`) are shown exactly in dialogs; some (with `[/]`) used to crash the sidebar.

### Added

- **Homebrew:** `brew tap 13Mai13/corral https://github.com/13Mai13/corral && brew install corral` (installs tmux and jq too).

## [0.1.0] - 2026-12-25

The first release: a tmux sidebar for all your Claude Code sessions. Install it with `uv tool install corral-agents` (the package is `corral-agents` on PyPI; the command is `corral`).

### Added

- **The sidebar:** every live session in one list with its status (working, asking permission, finished and waiting for you, idle), today's spend against a daily cap, and the session on stage next to it.
- **Keys for a small split keyboard:** one press on the base layer in the sidebar, and `Alt` keys that work anywhere in corral (`Alt+Space` sidebar ⇄ stage, `Alt+Tab` next session that needs you…).
- **Sessions:** start one in any folder (with Tab completion), rename, reorder (`Shift+J` / `Shift+K`), close, and bring closed ones back with `u`. After a reboot, corral offers to reopen what was open.
- **GitHub:** review requests, comments and mentions every 15 minutes, with a badge, desktop notifications and a list (`g`) that can start a Claude session on a pull request.
- **`corral --demo`:** fake agents in a throwaway world, no Claude Code needed.
- **`corral setup`, `corral doctor`, `corral plugin`, `corral uninstall`:** first-run setup, health checks with fixes, the Claude Code hooks, and a clean uninstall that never stops a running agent.
- **The Claude Code plugin** (`corral@corral`) that reports when a session asks for permission.

[0.2.0]: https://github.com/13Mai13/corral/releases/tag/v0.2.0
[0.1.1]: https://github.com/13Mai13/corral/releases/tag/v0.1.1
[0.1.0]: https://github.com/13Mai13/corral/releases/tag/v0.1.0
