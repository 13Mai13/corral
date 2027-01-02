"""corral-ctl: the commands tmux keybindings and popups call."""

import argparse
import os
import shutil
import signal
import subprocess
import sys
import time

from . import attention, config, core, folders, friendly, github, gitstate, recover, store
from .sessions import ago, read_claude_sessions

OTHER = "📁 other folder… (type a path, Tab completes)"


def _new_popup() -> int:
    """Pick a folder (recent ones, or any path with Tab completion) and a name."""
    fzf = shutil.which("fzf")
    directory, typed = "", ""
    if fzf:
        res = subprocess.run(
            [
                fzf,
                "--prompt",
                "directory> ",
                "--height",
                "100%",
                "--print-query",
                "--header",
                "New Claude session: pick a folder, or type a path (~/…) and Enter. Esc cancels.",
            ],
            input="\n".join([OTHER, *core.recent_dirs()]),
            stdout=subprocess.PIPE,
            text=True,
        )
        if res.returncode == 130:  # Esc / Ctrl-C
            return 1
        lines = res.stdout.split("\n")
        query, picked = lines[0].strip(), (lines[1].strip() if len(lines) > 1 else "")
        if picked and picked != OTHER:
            directory = picked
        elif picked == OTHER or folders.looks_like_path(query):
            typed = query if folders.looks_like_path(query) else ""
        else:
            return 1
    if not directory:
        directory = _ask_folder(typed)
    if not directory:
        return 1
    try:
        name = input(f"\n{directory}\nName (Enter to let Claude pick): ").strip()
    except (EOFError, KeyboardInterrupt):
        return 1
    if gitstate.repo_root(directory):  # in a repo: here, or isolated in a worktree of its own
        from . import worktrees

        branch = worktrees.branch_name(name or "session")
        try:
            where = (
                input(
                    f"Enter: start here · w: in a new worktree (branch {branch}) · b: on a branch you pick: "
                )
                .strip()
                .lower()
            )
        except (EOFError, KeyboardInterrupt):
            return 1
        picked = None
        if where == "b":
            picked = _pick_branch(directory, branch)
            if picked is None:
                return 1
        if where in ("w", "b"):
            try:
                directory = worktrees.create(directory, name or "session", branch=picked or None)
            except worktrees.WorktreeError as e:
                print(f"\n  No worktree: {e}")
                time.sleep(3)
                return 1
            print(f"  worktree: {directory}")
    core.new_session(directory, name)
    return 0


def _pick_branch(directory: str, new: str) -> str | None:
    """A branch to start on: "" for a new one named after the session, None if cancelled."""
    from . import worktrees

    first = f"+ a new branch: {new}"
    choices = [first, *worktrees.branches(directory)]
    fzf = shutil.which("fzf")
    if fzf:
        res = subprocess.run([fzf, "--prompt", "branch> ", "--height", "100%", "--no-sort",
                              "--header", "The session gets its own worktree on this branch. Esc cancels."],
                             input="\n".join(choices), stdout=subprocess.PIPE, text=True)  # fmt: skip
        if res.returncode != 0:
            return None
        picked = res.stdout.strip()
    else:
        for i, c in enumerate(choices, 1):
            print(f"{i:>3}  {c}")
        try:
            pick = input("Branch: ").strip()
        except (EOFError, KeyboardInterrupt):
            return None
        picked = choices[int(pick) - 1] if pick.isdigit() and 0 < int(pick) <= len(choices) else ""
    return "" if picked == first or not picked else picked


def _ask_folder(prefill: str = "") -> str:
    """A path prompt with shell-like Tab completion. Returns an existing folder or ""."""
    import readline

    home = os.path.expanduser("~")
    matches: list[str] = []

    def completer(text: str, state: int) -> str | None:
        nonlocal matches
        if state == 0:
            matches = folders.complete(readline.get_line_buffer(), home)
        return matches[state] if state < len(matches) else None

    readline.set_completer(completer)
    readline.set_completer_delims("\n")  # the whole line is one path, spaces included
    if "libedit" in (readline.__doc__ or ""):
        readline.parse_and_bind("bind ^I rl_complete")
    else:
        readline.parse_and_bind("tab: complete")
    if prefill:
        readline.set_startup_hook(lambda: readline.insert_text(prefill))
    print("\nFolder for the new session. Tab completes, ~ is home, Enter on empty cancels.")
    try:
        text = input("folder> ").strip()
    except (EOFError, KeyboardInterrupt):
        return ""
    finally:
        readline.set_startup_hook(None)
    if not text:
        return ""
    path = folders.expand(text, home)
    if os.path.isdir(path):
        return path
    if os.path.exists(path):
        print(f"Not a folder: {path}")
        time.sleep(2)
        return ""
    try:
        yes = input(f"{path} doesn't exist. Create it? [y/N] ").strip().lower() == "y"
    except (EOFError, KeyboardInterrupt):
        return ""
    if not yes:
        return ""
    os.makedirs(path)
    return path


def _recover_popup() -> int:
    """All your sessions in one list: running ones first (Enter puts it on stage), then
    everything open last time, then closed ones (Enter resumes it)."""
    live = {s.session_id for s in read_claude_sessions()}
    last = recover.restorable(store.load().get("last_open", []), live)
    closed = recover.closed_sessions(live)
    running = sorted(core.snapshot().sessions, key=lambda s: -s.last_active)
    if not closed and not last and not running:
        print("\n  No sessions yet, running or closed.")
        time.sleep(2)
        return 1
    now = time.time()
    rows = []
    for s in running:
        folder = os.path.basename(s.cwd)[:22]
        rows.append((f"live:{s.pane_id}", f"● running  {folder:<22}  {s.display_name}"))
    if last:
        rows.append(
            ("all", f"↺ all {len(last)} open last time: " + ", ".join(e.get("name") or "?" for e in last))
        )
    for c in closed:
        folder = os.path.basename(c.cwd)[:22]
        rows.append((c.session_id, f"{ago(c.last_active, now):>7}  {folder:<22}  {c.label}"))

    fzf = shutil.which("fzf")
    if fzf:
        res = subprocess.run(
            [
                fzf,
                "--prompt",
                "sessions> ",
                "--height",
                "100%",
                "--delimiter",
                "\t",
                "--with-nth",
                "2..",
                "--no-sort",
                "--header",
                "Your sessions: Enter opens a running one or resumes a closed one (type to filter, Esc to cancel)",
            ],
            input="\n".join(f"{k}\t{label}" for k, label in rows),
            stdout=subprocess.PIPE,
            text=True,
        )
        key = res.stdout.split("\t", 1)[0].strip()
    else:
        for i, (_, label) in enumerate(rows, 1):
            print(f"{i:>3}  {label}")
        try:
            pick = input("\nNumber (Enter to cancel): ").strip()
        except EOFError:
            pick = ""
        key = rows[int(pick) - 1][0] if pick.isdigit() and 0 < int(pick) <= len(rows) else ""
    if not key:
        return 1
    if key.startswith("live:"):
        core.goto(core.snapshot(), key.removeprefix("live:"))
    elif key == "all":
        core.restore(last)
    else:
        c = next(c for c in closed if c.session_id == key)
        core.resume(c.session_id, c.cwd)
    return 0


def _issues_popup() -> int:
    """Open issues assigned to you: pick one, and an agent starts on it in your local clone
    (or in a new worktree of it), told to plan first and never act on GitHub by itself."""
    import json

    from . import worktrees

    print("checking GitHub…", end="\r", flush=True)
    res = subprocess.run(["gh", "search", "issues", "--assignee=@me", "--state=open", "--limit", "50",
                          "--json", "repository,number,title,url"], capture_output=True, text=True)  # fmt: skip
    print("\r\033[K", end="", flush=True)
    try:
        issues = json.loads(res.stdout) if res.returncode == 0 else None
    except ValueError:
        issues = None
    if issues is None:
        print("\n  Couldn't ask GitHub (is gh installed and logged in?).")
        time.sleep(3)
        return 1
    if not issues:
        print("\n  🐓 No open issues are assigned to you.")
        time.sleep(2)
        return 0
    rows = [((i.get("repository") or {}).get("nameWithOwner", ""), str(i.get("number", "")), i.get("title", ""),
             i.get("url", "")) for i in issues]  # fmt: skip
    labels = [f"{repo}#{n}  {title}" for repo, n, title, _ in rows]
    fzf = shutil.which("fzf")
    picked = None
    if fzf:
        res = subprocess.run([fzf, "--prompt", "issue> ", "--height", "100%", "--no-sort",
                              "--header", "Enter: start an agent on it · Esc: close"],
                             input="\n".join(labels), stdout=subprocess.PIPE, text=True)  # fmt: skip
        if res.returncode == 0 and res.stdout.strip() in labels:
            picked = rows[labels.index(res.stdout.strip())]
    else:
        for i, label in enumerate(labels, 1):
            print(f"{i:>3}  {label}")
        try:
            pick = input("\nNumber (Enter to close): ").strip()
        except (EOFError, KeyboardInterrupt):
            pick = ""
        if pick.isdigit() and 0 < int(pick) <= len(rows):
            picked = rows[int(pick) - 1]
    if not picked:
        return 0
    repo, number, title, url = picked
    clone = github.find_clone(repo, core.recent_dirs())
    if not clone:
        print(f"\n  No local clone of {repo} found among your recent folders.")
        clone = _ask_folder()
        if not clone:
            return 1
    name = f"{number} {title}"
    try:
        where = (
            input(f"Enter: start in {clone} · w: in a new worktree (branch {worktrees.branch_name(name)}): ")
            .strip()
            .lower()
        )
    except (EOFError, KeyboardInterrupt):
        return 1
    if where == "w":
        try:
            clone = worktrees.create(clone, name)
        except worktrees.WorktreeError as e:
            print(f"\n  No worktree: {e}")
            time.sleep(3)
            return 1
    core.new_session(clone, f"#{number} {title}"[:60], prompt=github.issue_prompt(repo, number, title, url))
    return 0


def _my_prs_popup() -> int:
    """Your open PRs, what needs doing first. Enter opens one in the browser."""
    from . import mine

    print("checking GitHub…", end="\r", flush=True)
    prs = mine.fetch()
    print("\r\033[K", end="", flush=True)
    if prs is None:
        print("\n  Couldn't ask GitHub (is gh installed and logged in?).")
        time.sleep(3)
        return 1
    if not prs:
        print("\n  🐓 You have no open pull requests.")
        time.sleep(2)
        return 0
    rows = [(p.url, mine.row(p)) for p in prs]
    fzf = shutil.which("fzf")
    url = ""
    if fzf:
        res = subprocess.run(
            [fzf, "--prompt", "my PRs> ", "--height", "100%", "--no-sort", "--delimiter", "\t",
             "--with-nth", "2..", "--header", "Enter: open in browser · Esc: close"],
            input="\n".join(f"{u}\t{label}" for u, label in rows), stdout=subprocess.PIPE, text=True,
        )  # fmt: skip
        url = res.stdout.strip().split("\t", 1)[0] if res.returncode == 0 else ""
    else:
        for n, (_, label) in enumerate(rows, 1):
            print(f"{n:>3}  {label}")
        try:
            pick = input("\nNumber to open (Enter to close): ").strip()
        except (EOFError, KeyboardInterrupt):
            pick = ""
        if pick.isdigit() and 0 < int(pick) <= len(rows):
            url = rows[int(pick) - 1][0]
    if url:
        github.open_in_browser(url)
    return 0


def _github_popup() -> int:
    """What needs you on GitHub. Enter opens it in the browser; Ctrl-S starts a Claude
    session on it in your local clone of the repo."""
    if not github.available():
        print(
            "\n  GitHub notifications are off.\n  They need the gh CLI (gh auth login) and CORRAL_GH_POLL > 0."
        )
        time.sleep(3)
        return 1
    print("checking GitHub…", end="\r", flush=True)
    fresh = github.fetch()
    print("\r\033[K", end="", flush=True)  # clear the "checking" line
    with store.update() as ui:
        gh = ui.setdefault("gh", {})
        if fresh is not None:
            gh["items"], gh["checked_at"] = github.to_dicts(fresh), time.time()
        items, opened = github.from_dicts(gh.get("items", [])), dict(gh.get("opened", {}))
    if not items:
        print("\n  🐓 Nothing on GitHub needs you. All clear.")
        time.sleep(2)
        return 0
    pending = {i.id for i in github.pending(items, opened)}
    now = time.time()
    # Not-yet-opened first, then the rest (dimmed with ·), each newest first.
    items.sort(key=lambda i: (i.id not in pending, -datetime_ts(i.updated_at)))
    rows = [
        (
            i.id,
            f"{'●' if i.id in pending else '·'} {i.label:<9} {i.ref:<24} {i.title}  "
            f"({github.ago_iso(i.updated_at, now)})",
        )
        for i in items
    ]
    fzf = shutil.which("fzf")
    key, action = "", "open"
    if fzf:
        res = subprocess.run(
            [fzf, "--prompt", "github> ", "--height", "100%", "--no-sort",
             "--delimiter", "\t", "--with-nth", "2..", "--expect", "ctrl-s,ctrl-o,ctrl-e,ctrl-r",
             "--header", "Enter: browser · Ctrl-O: PR overview · Ctrl-E: …with the agent's · Ctrl-S: review session · Ctrl-R: its drafts · Esc"],
            input="\n".join(f"{k}\t{label}" for k, label in rows),
            stdout=subprocess.PIPE, text=True,
        )  # fmt: skip
        lines = res.stdout.splitlines()
        if len(lines) >= 2:
            action = {"ctrl-s": "session", "ctrl-o": "overview", "ctrl-e": "explain", "ctrl-r": "drafts"}.get(
                lines[0], "open"
            )
            key = lines[1].split("\t", 1)[0]
    else:
        for n, (_, label) in enumerate(rows, 1):
            print(f"{n:>3}  {label}")
        try:
            pick = input(
                "\nNumber to open (o3 = PR overview, e3 = with the agent's, s3 = review session, r3 = its drafts; Enter closes): "
            ).strip()
        except (EOFError, KeyboardInterrupt):
            pick = ""
        if pick[:1] in ("s", "o", "e", "r"):
            action, pick = {"s": "session", "o": "overview", "e": "explain", "r": "drafts"}[pick[0]], pick[1:]
        if pick.isdigit() and 0 < int(pick) <= len(rows):
            key = rows[int(pick) - 1][0]
    item = next((i for i in items if i.id == key), None)
    if not item:
        return 1
    with store.update() as ui:
        ui.setdefault("gh", {}).setdefault("opened", {})[item.id] = item.updated_at
    github.mark_read(item)
    if action == "open":
        github.open_in_browser(item.url)
        return 0
    if action == "drafts":
        return _drafts(item.repo, item.number) if item.kind == "PullRequest" and item.number else 1
    if action in ("overview", "explain"):
        if item.kind != "PullRequest" or not item.number:
            print(f"\n  {item.ref} isn't a pull request: no overview.")
            time.sleep(2)
            return 1
        return _pr(item.repo, item.number, explain=action == "explain")
    clone = github.find_clone(item.repo, core.recent_dirs())
    if not clone:
        print(f"\n  No local clone of {item.repo} found among your recent folders.")
        clone = _ask_folder()
        if not clone:
            return 1
    if item.kind == "PullRequest" and item.number:  # where the session drafts its review comments
        from . import drafts

        where = drafts.path(item.repo, item.number)
        if not where.exists():
            where.parent.mkdir(parents=True, exist_ok=True)
            where.write_text(drafts.template(item.repo, item.number))
    style = ""
    if item.reason == "review_requested":
        style = _pick_style(github.review_styles())
        if style is None:
            return 0  # cancelled
    core.new_session(clone, f"{item.label}: {item.ref}", prompt=github.session_prompt(item, style))
    return 0


def datetime_ts(iso: str) -> float:
    from datetime import datetime

    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).timestamp()
    except ValueError:
        return 0.0


def _preview(pane: str) -> int:
    """A session's screen, refreshed every second, until any key. The stage doesn't change."""
    import select
    import termios
    import tty

    from . import tmux

    w = core.snapshot()
    s = w.by_pane(pane)
    title = f"🐓 preview: {s.display_name if s else pane} · any key closes"
    fd = sys.stdin.fileno()
    saved = termios.tcgetattr(fd) if os.isatty(fd) else None
    try:
        if saved:
            tty.setcbreak(fd)  # single key presses, no echo
        while True:
            screen = tmux.run("capture-pane", "-p", "-e", "-t", pane)
            if not screen and not tmux.run("display-message", "-p", "-t", pane, "#{pane_id}").strip():
                print("\n   That session has closed.")
                time.sleep(1.5)
                return 0
            sys.stdout.write("\033[2J\033[H\033[2m" + title + "\033[0m\n\n" + screen.rstrip("\n"))
            sys.stdout.flush()
            if select.select([fd], [], [], 1.0)[0]:
                os.read(fd, 64)
                return 0
    finally:
        if saved:
            termios.tcsetattr(fd, termios.TCSADRAIN, saved)


def _placeholder() -> int:
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    print(
        "\n\n   🐓 Nobody on stage yet.\n\n"
        "   n in the sidebar      new session\n"
        "   u in the sidebar      recover a session\n"
        "   Alt+Space             go to the sidebar\n"
        "   ? in the sidebar      all keys\n"
    )
    while True:
        time.sleep(3600)


def _status() -> int:
    w = core.snapshot()
    st = w.stage
    for i, s in enumerate(w.sessions, 1):
        mark = ">" if st and s.pane_id == st.id else " "
        print(f"{mark}{i:>2} {s.state:<10} {s.pane_id:<5} {s.display_name}  ({s.cwd})")
    for s in w.outside:
        print(f"  -- outside {s.pane.session if s.pane else '?'}: {s.display_name}")
    return 0


def _short_status() -> int:
    """`🔴1 🟡2 🟢3`, for `#(corral-ctl status --short)` in a tmux status line."""
    w = core.snapshot()
    core.mark_stuck(w, config.load().agents.stuck_after)
    print(attention.short_status(w.sessions))
    return 0


def _pick_style(styles: dict[str, str]) -> str | None:
    """Which review style (see github.review_styles): its focus text, or None if you cancelled."""
    if len(styles) == 1:
        return next(iter(styles.values()))
    names = list(styles)
    fzf = shutil.which("fzf")
    if fzf:
        res = subprocess.run(
            [fzf, "--prompt", "review style> ", "--height", "100%", "--no-sort", "--delimiter", "\t",
             "--header", "How should the agent review it? Your own: ~/.config/corral/prompts/<style>.md"],
            input="\n".join(f"{n}\t{styles[n][:90]}" for n in names), stdout=subprocess.PIPE, text=True,
        )  # fmt: skip
        name = res.stdout.strip().split("\t", 1)[0] if res.returncode == 0 else ""
        return styles.get(name)
    for i, n in enumerate(names, 1):
        print(f"{i:>3}  {n:<10} {styles[n][:70]}")
    try:
        pick = input("\nStyle (Enter for review): ").strip()
    except (EOFError, KeyboardInterrupt):
        return None
    if not pick:
        return styles[names[0]]
    return styles[names[int(pick) - 1]] if pick.isdigit() and 0 < int(pick) <= len(names) else None


def _worktrees(folder: str) -> int:
    """corral's worktrees of this folder's repo, with what keeps each; remove one after asking.
    Its branch stays; one with a session in it, or uncommitted work, is never removed."""
    from . import worktrees

    found = worktrees.corral_worktrees(folder)
    if not found:
        print("\n  No worktrees made by corral in this repo (n, then w, makes one).")
        if sys.stdout.isatty():
            time.sleep(2)
        return 0
    running = [s.cwd for s in core.snapshot().sessions] if shutil.which("tmux") else []
    rows = [(w, worktrees.why_keep(w.path, running)) for w in found]
    labels = [f"{w.branch}" + (f"  · {why}" if why else "  · can go") for w, why in rows]
    fzf = shutil.which("fzf")
    picked = None
    if fzf:
        res = subprocess.run([fzf, "--prompt", "worktree> ", "--height", "100%", "--no-sort",
                              "--header", "Enter: remove it (its branch stays) · Esc: close"],
                             input="\n".join(labels), stdout=subprocess.PIPE, text=True)  # fmt: skip
        if res.returncode == 0 and res.stdout.strip() in labels:
            picked = rows[labels.index(res.stdout.strip())]
    else:
        for i, label in enumerate(labels, 1):
            print(f"{i:>3}  {label}")
        try:
            pick = input("\nNumber to remove (Enter to close): ").strip()
        except (EOFError, KeyboardInterrupt):
            pick = ""
        if pick.isdigit() and 0 < int(pick) <= len(rows):
            picked = rows[int(pick) - 1]
    if not picked:
        return 0
    wt, why = picked
    if why:
        print(f"\n  {wt.branch}: kept: {why}.")
        if sys.stdout.isatty():
            time.sleep(3)
        return 1
    try:
        sure = input(f"\n  Remove the worktree {wt.path}? Its branch {wt.branch} stays. [y/N] ")
    except (EOFError, KeyboardInterrupt):
        return 0
    if sure.strip().lower() != "y":
        return 0
    try:
        worktrees.remove(wt.path)
    except worktrees.WorktreeError as e:
        print(f"  {e}")
        return 1
    print(f"  removed {wt.path} (branch {wt.branch} kept)")
    return 0


def _changes(folder: str) -> int:
    """What the session in `folder` changed, by kind of file, then the diff. In a terminal, in a
    pager (through delta if you have it)."""
    from . import pr

    got = gitstate.session_changes(folder)
    if got is None:
        print(f"\n  {folder} isn't in a git repository: nothing to compare with.")
        if sys.stdout.isatty():
            time.sleep(2)
        return 1
    title, files, diff = got
    if not files:
        print(f"\n  {title}: nothing.")
        if sys.stdout.isatty():
            time.sleep(2)
        return 0
    head = f"{title}\n\n" + pr.shape([pr.ChangedFile(p, a, r) for p, a, r in files]) + "\n\n"
    if not sys.stdout.isatty() or not shutil.which("less"):
        print(head + diff)
        return 0
    delta = shutil.which("delta")
    if delta:
        shown = subprocess.run([delta, "--paging=never"], input=diff, capture_output=True, text=True).stdout
    else:
        shown = _color_diff(diff)
    subprocess.run(["less", "-R", "-S", "-+F"], input=head + shown, text=True)
    return 0


def _color_diff(diff: str) -> str:
    """git's colours, for a diff we built (it includes new files git doesn't diff)."""

    def color(line: str) -> str:
        if line.startswith(("diff --git", "+++", "---")):
            return "1"
        if line.startswith("@@"):
            return "36"
        return {"+": "32", "-": "31"}.get(line[:1], "")

    return "".join(
        f"\033[{c}m{line}\033[0m\n" if (c := color(line)) else f"{line}\n" for line in diff.splitlines()
    )


def _drafts(repo: str, number: str) -> int:
    """Review comments the agent drafted for a PR: shown, editable, posted only on your yes."""
    import datetime

    from . import drafts

    path = drafts.path(repo, number)
    while True:
        text = path.read_text() if path.exists() else ""
        general, comments = drafts.parse(text)
        if not general and not comments:
            print(f"\n  no drafts for {repo}#{number} yet. Start a review session on it with Ctrl-S in the")
            print("  GitHub list: it writes the comments it would post there, for you to approve here.")
            return 0
        n = len(comments)
        print(f"\n  Review drafts for {repo}#{number}: {n} line comment{'s' * (n != 1)}"
              + (" and a general one" if general else "") + "\n")  # fmt: skip
        for c in comments:
            print(f"  {c.path}:{c.line}")
            print("\n".join(f"    {line}" for line in c.body.splitlines()))
        if general:
            print("  general\n" + "\n".join(f"    {line}" for line in general.splitlines()))
        try:
            choice = input("\n  [p]ost to GitHub · [e]dit · [q]uit: ").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return 0
        if choice == "e":
            subprocess.run([os.environ.get("EDITOR") or "vi", str(path)])
            continue
        if choice != "p":
            return 0
        try:
            sure = input(f"  Post these as a review on {repo}#{number}? Everyone on the PR sees them. [y/N] ")
        except (EOFError, KeyboardInterrupt):
            return 0
        if sure.strip().lower() != "y":
            print("  Not posted. The drafts stay.")
            return 0
        problem = drafts.post(repo, number, general, comments)
        if problem:
            print(f"  GitHub didn't take it: {problem}\n  The drafts stay; edit them and try again.")
            return 1
        stamp = datetime.datetime.now().strftime("%Y%m%d-%H%M%S")
        path.rename(path.with_name(f"{path.stem}.posted-{stamp}.md"))  # kept, never posted twice
        print(f"  Posted to {repo}#{number}.")
        return 0


def _pr(repo: str, number: str, explain: bool = False) -> int:
    """A PR's shape: the agent's overview if there is one (or `explain` asks for it), changed
    lines by kind of file, its files by kind, then what people said. In a terminal, in a pager."""
    from . import pr

    if sys.stdout.isatty():
        print("checking GitHub…", end="\r", flush=True)
    got = pr.fetch(repo, number)
    if got is None:
        print(f"\r\033[K  couldn't get {repo}#{number} (is gh logged in, and can it see that repo?)")
        return 1
    said = pr.cached_explanation(repo, number, got.head)
    if explain and not said:
        if sys.stdout.isatty():
            print("\r\033[Kasking the agent for an overview (this can take a minute)…", end="", flush=True)
        said = (
            pr.explain(repo, number, got)
            or "(the agent couldn't give an overview; is it installed and logged in?)"
        )
    text = "\n\n".join([
        pr.summary(repo, number, got.title, got.files),  # the shape,
        pr.explanation_section(said),  # the agent's orientation,
        pr.file_groups(got.files),  # the files,
        pr.conversation(got.messages),  # what people said
    ])  # fmt: skip
    pager = shutil.which("less")
    if sys.stdout.isatty() and pager:
        subprocess.run([pager, "-R", "-S", "-+F"], input=text, text=True)
    else:
        print(text)
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="corral-ctl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("goto")
    g.add_argument("n", type=int)
    c = sub.add_parser("cycle")
    c.add_argument("step", type=int)
    dnd = sub.add_parser("dnd")  # do not disturb: for N minutes, or off
    dnd.add_argument("minutes")
    prp = sub.add_parser("pr")  # a PR's shape before its diff
    prp.add_argument(
        "--explain", action="store_true", help="ask the agent for an overview (costs a model call)"
    )
    prp.add_argument("repo")
    prp.add_argument("number")
    wt = sub.add_parser("worktrees")  # corral's worktrees of a repo: remove finished ones safely
    wt.add_argument("folder")
    ch = sub.add_parser("changes")  # what a session changed: its branch, its edits, its new files
    ch.add_argument("folder")
    dr = sub.add_parser("drafts")  # review comments the agent drafted: edit, then post on your yes
    dr.add_argument("repo")
    dr.add_argument("number")
    sh = sub.add_parser("show")  # what clicking a notification runs
    sh.add_argument("pane")
    pv = sub.add_parser("preview")
    pv.add_argument("pane")
    t = sub.add_parser("toggle")
    t.add_argument("pane", nargs="?", default="")
    for name in (
        "back",
        "next-waiting",
        "prev-waiting",
        "stage",
        "sidebar",
        "zoom",
        "refill",
        "adopt",
        "new-popup",
        "recover-popup",
        "github-popup",
        "placeholder",
        "stop",
        "my-prs-popup",
        "issues-popup",
    ):
        sub.add_parser(name)
    stp = sub.add_parser("status")
    stp.add_argument("--short", action="store_true", help="one line of counts, for a tmux status bar")
    args = ap.parse_args(argv)

    if args.cmd == "placeholder":
        return _placeholder()
    if args.cmd == "new-popup":
        return _new_popup()
    if args.cmd == "recover-popup":
        return _recover_popup()
    if args.cmd == "issues-popup":
        return _issues_popup()
    if args.cmd == "my-prs-popup":
        return _my_prs_popup()
    if args.cmd == "github-popup":
        return _github_popup()
    if args.cmd == "preview":
        return _preview(args.pane)
    if args.cmd == "stop":
        core.stop()
        return 0
    if args.cmd == "worktrees":
        return _worktrees(args.folder)
    if args.cmd == "changes":
        return _changes(args.folder)
    if args.cmd == "drafts":
        return _drafts(args.repo, args.number)
    if args.cmd == "pr":
        return _pr(args.repo, args.number, explain=args.explain)
    if args.cmd == "status":
        return _short_status() if args.short else _status()
    if args.cmd == "dnd":
        if args.minutes == "off":
            core.set_quiet(None)
            print("notifications on")
            return 0
        try:
            minutes = float(args.minutes)
        except ValueError:
            print("corral-ctl dnd: give minutes (like 60) or off", file=sys.stderr)
            return 2
        until = core.set_quiet(minutes)
        print(f"do not disturb until {time.strftime('%H:%M', time.localtime(until))}")
        return 0

    w = core.snapshot()
    if args.cmd == "goto":
        core.goto_index(w, args.n)
    elif args.cmd == "show":
        if w.by_pane(args.pane):  # it may have closed since the notification
            core.goto(w, args.pane)
    elif args.cmd == "back":
        core.back(w)
    elif args.cmd == "next-waiting":
        core.next_waiting(w)
    elif args.cmd == "prev-waiting":
        core.next_waiting(w, -1)
    elif args.cmd == "cycle":
        core.cycle(w, args.step)
    elif args.cmd == "toggle":
        core.toggle_focus(w, args.pane)
    elif args.cmd == "stage":
        core.focus_stage(w)
    elif args.cmd == "sidebar":
        core.focus_sidebar(w)
    elif args.cmd == "zoom":
        core.zoom(w)
    elif args.cmd == "adopt":
        n = core.adopt(w, force=True)
        if n:
            core.refill(core.snapshot())
        print(f"adopted {n} pane(s)")
    elif args.cmd == "refill":
        core.refill(w)
    return 0


def cli() -> int:
    # Popups close as soon as they exit, so pause there to let the message be read.
    popup = len(sys.argv) > 1 and sys.argv[1].endswith("-popup")
    return friendly.run(main, "corral-ctl", pause=popup)


if __name__ == "__main__":
    sys.exit(cli())
