# Contributing to corral

Thanks for helping improve corral. This guide covers local setup, running the tests, and opening a pull request.

## Setup

corral uses [uv](https://docs.astral.sh/uv/) for dependency management. From the repository root:

```bash
uv sync
```

tmux must be installed and on your `PATH` to run the integration and end to end tests, because they drive a real tmux server.

## Run the tests

```bash
uv run pytest
```

The suite is organised in three layers:

- `tests/unit/` covers pure logic and runs without tmux.
- `tests/integration/` exercises the code against a real tmux server.
- `tests/e2e/` runs corral end to end in tmux.

Please make sure the full suite passes before opening a pull request.

## Making a change

1. Fork the repository and create a branch from `main`.
2. Write a failing test first, then make it pass. Keep the change focused on one issue or feature.
3. Follow the style of the surrounding code, and update the README or `docs/` when behaviour changes.
4. Run `uv run pytest` and confirm everything is green.

## Pull requests

Open your pull request against `main`. Describe what changed and why, link any related issue, and note how you tested the change. Small, focused pull requests are easier to review and merge.

## Reporting issues

Search the existing issues before opening a new one. Include your operating system, tmux version, and steps to reproduce the problem. Please remove any tokens or other secrets from logs before sharing them.
