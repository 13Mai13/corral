# Contributing to corral 🐓

Thanks for wanting to help. This guide covers setup, how corral is tested (it drives a real
tmux server, so its tests are a bit unusual), and what a good pull request looks like.

## Setup

You need [uv](https://docs.astral.sh/uv/), tmux ≥ 3.2 and `jq`. Then:

```sh
git clone https://github.com/13Mai13/corral.git && cd corral
uv sync
uv run corral --demo   # corral with fake agents; no Claude Code needed
```

`--demo` runs in its own throwaway world (its own tmux server and folders), so it never touches
your real sessions. It's the quickest way to see a change working.

## Tests

```sh
uv run pytest -n 6             # everything, in parallel: about a minute and a half
uv run pytest                  # everything, one test at a time: about 5 minutes
uv run pytest tests/unit       # pure logic, under a second
uv run pytest tests/integration/test_performance.py   # timing: alone (skipped under -n)
uv run ruff format . && uv run ruff check .
```

Each parallel worker gets its own test world (temporary folders and tmux server), so tests
never see each other. The test world also makes the sidebar look 4 times a second
(`CORRAL_TICK=0.25`) so end-to-end checks don't wait a second each; `ticks(n)` waits for n
looks. Flaky in parallel means a race: in corral, or in a test that types before a prompt
has focus (use `type_into_prompt` / `find`).

The tests come in three layers:

| Layer | What it drives |
| --- | --- |
| `tests/unit` | Pure functions: status logic, cost, layout, parsing, doctor checks |
| `tests/integration` | `corral.core` and the `corral` / `corral-ctl` commands, on a real tmux server with fake agents |
| `tests/e2e` | The real sidebar in a tmux pane, driven by keystrokes and checked on screen |

### The test world

Every test runs in a throwaway world set up by [`tests/conftest.py`](tests/conftest.py) before
corral is imported: its own Claude config folder, corral state folder and tmux server, no
`~/.tmux.conf`, and `SHELL=/bin/sh`. Your real sessions, settings and tmux are never touched.

Outside tools are replaced at the boundary, never inside corral:

- [`corral/fakeagent.py`](corral/fakeagent.py) stands in for Claude Code. It registers a
  session, writes a transcript and hook events, draws a prompt box, and reacts to what's typed
  into it: a task, `/ask <tool>` (a permission request, answered with `y`), `/rename <name>`.
- `claude` is a stub that refuses to run, so a test can never start the real one.
- `fzf`, `gh`, `osascript` / `notify-send` and `claude plugin` are fakes that record what they
  were asked, so tests can check it.
- `tmux` is guarded: a test that tries to reach a tmux server outside its world fails. (Plain
  `tmux` silently falls back to the default server, which is *yours*, when `TMUX_TMPDIR`
  points at a folder that's gone; the guard exists because that happened.)

### Writing a test

- **New behaviour: test first.** Write the test, watch it fail for the right reason, then
  write the least code that makes it pass.
- **Test what a user or caller sees**, through the public seam: a function's result, a
  command's output, what's on the sidebar's screen. Not private helpers or call counts.
- **Then break the code on purpose** and check that the test fails. A test that still passes
  with the feature removed isn't testing it. This has caught many weak tests in this repo.
- **Flaky means a bug.** If a test passes only sometimes, find out why before going further.
  It's usually a real race (several were) rather than a slow machine.

## Pull requests

- **Comment on the issue before you start**, so we can agree on the approach and nobody does
  work that ends up declined. Pull requests that nobody asked for may be closed.
- One issue per pull request. Branch from `main`.
- The [PR template](.github/pull_request_template.md) asks for `Closes #<issue number>`, then
  **What** and **Why** as short bullet points. The issue can hold the details.
- Commit messages start with what kind of change it is: `feat:`, `fix:`, `docs:`, `test:`,
  `ci:`, `build:`.
- When users would notice the change, add a file to [`changes/`](changes/README.md), like
  `attention-queue.added.md`, holding the changelog line. Don't edit `CHANGELOG.md`: separate
  files mean pull requests never conflict over it. Update the README when a key or setting changes.
- CI must pass: lint, then all three test layers on Ubuntu. macOS runs after merge and isn't
  required (GitHub often has no macOS machines free).
- Pull requests from first-time contributors wait for a maintainer before CI runs.

New to corral? Issues labelled [`good first issue`](https://github.com/13Mai13/corral/labels/good%20first%20issue)
are small and self-contained, and the [roadmap](https://github.com/13Mai13/corral/issues/119)
shows what's planned.

## Reporting a problem

- **A bug:** open an issue with your OS, terminal, tmux version (`tmux -V`) and what you did.
  `corral doctor` output helps a lot. Remove anything private (paths, session names) first.
- **A security problem:** please don't open a public issue. See [SECURITY.md](SECURITY.md)
  for how to report it privately and what's most worth reporting.

Releasing is described in the README's [Releasing](README.md#releasing) section.
