# Changelog

All notable changes to corral. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- **An attention queue:** `Tab` / `Alt+Tab` now go to whoever has waited longest (asking for permission or done alike), then the next, round again; `Shift+Tab` goes back. The "needs you first" sort (`Shift+S`) shows the same queue as a list.
- **Click a notification to open that session:** with `terminal-notifier` installed, clicking an agent's notification puts it on the stage, focused, and brings your terminal forward. Without it, notifications work as before; `corral doctor` suggests it.
- **A notification when a background agent asks for permission:** `🔴 api needs you`, with the agent's own question (`Claude needs your permission to use Bash`), once per request.
- **A notification when a background agent finishes:** `✅ api finished`, once, when an agent that isn't on the stage goes from working to waiting for you.
- **Resizable sidebar (`<` `>`):** narrower or wider by two columns, or drag the border with the mouse. The width is remembered, and a terminal resize no longer snaps it back to the default.
- **Compact rows (`d`):** one line per session (number, icon, name, `idle 3m`), twice as many on screen; `d` again for the full rows. Remembered.
- **Your own keys:** `~/.config/corral/keys.toml` changes any sidebar or global key (`pin = "p"`, `zoom = "M-m"`). Keys you don't name keep their defaults, and `corral doctor` reports unknown actions, keys that moved to another action, and a file that doesn't parse.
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

### Fixed

- **Renaming from the sidebar (`r`) works again.** The prompt opened but never received your typing (broken since 0.1.0; `/rename` inside Claude always worked).
- Corral keeps the five most recent distinct damaged copies of `ui.json` byte for byte in `ui.json.broken` and numbered backups. If reading or backing up fails, it continues with default sidebar settings and logs the error once until it changes or a read succeeds. (thanks @Lazarus-coder)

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
