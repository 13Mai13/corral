# Changes waiting for the next release

One file per change users would notice: `<anything>.<section>.md`, where section is one of
`added`, `changed`, `fixed`, `removed`, `security`. Write the entry the way the lines in
[`CHANGELOG.md`](../CHANGELOG.md) read, for example `attention-queue.added.md`:

```markdown
**An attention queue:** `Tab` goes to whoever has waited longest.
```

A release folds them into `CHANGELOG.md` (`uv run python scripts/changelog.py release X.Y.Z`).
Separate files mean two pull requests never conflict over the changelog.
