# Troubleshooting

Use this guide when the corral sidebar does not appear, a session is missing, or a status or notification looks wrong. Corral watches Claude Code sessions in tmux, so most problems come from the terminal, tmux, the plugin, or an optional integration.

## Run the doctor first

```bash
corral doctor
```

The doctor checks `tmux`, `jq`, the Claude plugin, hooks, state, the sidebar, and the optional `gh` integration. Note the first failing check before changing configuration. Also record your operating system, terminal, tmux version, Python version, and corral version.

To separate display problems from session detection problems, try the demo:

```bash
corral demo
```

If the demo renders correctly, the sidebar itself is probably working and the problem is more likely to be session detection, hooks, or state.

## The sidebar does not appear

1. Confirm that you are inside a tmux session and that the current window is wide enough for the sidebar.
2. Check whether the tmux binding was installed by `corral setup`, then restart tmux or reload your tmux configuration.
3. On macOS terminals, check the Option as Alt or Meta setting described in the README if the keyboard shortcut does not reach tmux.
4. Run `corral doctor` again after each change so that you can tell which step helped.

## A session is missing or has the wrong status

- Confirm that the Claude Code session is running inside tmux. Sessions outside tmux are not shown in the sidebar.
- Check that the Claude plugin is enabled and that its hooks are installed.
- Wait for the next refresh after starting or stopping a session, then check whether the status changes.
- If one session is stale, note what it was doing when the status stopped updating, such as waiting for approval, running a tool, or finishing a turn.

## GitHub notifications look wrong

The `gh` integration is optional. Confirm that `gh` is installed, signed in, and able to list notifications from the same shell environment. If notifications are stale, compare the sidebar with `gh` output before changing corral settings.

## Reporting a problem

Open an issue with the doctor output, the setup details above, the steps to reproduce the problem, and the expected and actual behaviour. Remove private repository names, branch names, file paths, and notification details before posting.
