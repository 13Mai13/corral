"""A PR's shape before its diff: changed lines by kind of file, and the files grouped the same way."""

from corral.pr import ChangedFile, kind_of, overview, totals


def test_each_file_gets_a_kind():
    kinds = {
        "src/checkout/cart.py": "source",
        "web/app/Cart.tsx": "source",
        "tests/test_cart.py": "tests",
        "web/app/Cart.test.tsx": "tests",
        "pkg/cart_test.go": "tests",
        "spec/cart_spec.rb": "tests",
        "uv.lock": "generated",
        "package-lock.json": "generated",
        "api/v1/cart_pb2.py": "generated",
        "web/__snapshots__/Cart.test.tsx.snap": "generated",
        "gen/openapi/client.ts": "generated",
        "CLAUDE.md": "agent notes",
        "web/AGENTS.md": "agent notes",
        ".claude/settings.json": "agent notes",
        "README.md": "docs",
        "docs/cart.md": "docs",
        ".github/workflows/ci.yml": "config",
        "pyproject.toml": "config",
        "Dockerfile": "config",
    }
    assert {path: kind_of(path) for path in kinds} == kinds


def test_totals_per_kind_most_attention_first():
    files = [
        ChangedFile("uv.lock", 900, 850),
        ChangedFile("src/cart.py", 40, 10),
        ChangedFile("tests/test_cart.py", 60, 0),
        ChangedFile("src/price.py", 5, 5),
        ChangedFile("CLAUDE.md", 3, 1),
    ]
    assert totals(files) == [
        ("source", 2, 45, 15),
        ("tests", 1, 60, 0),
        ("agent notes", 1, 3, 1),
        ("generated", 1, 900, 850),
    ]


def test_the_overview_shows_the_shape_then_the_files_by_kind():
    files = [
        ChangedFile("uv.lock", 900, 850),
        ChangedFile("src/cart.py", 40, 10),
        ChangedFile("tests/test_cart.py", 60, 0),
    ]
    text = overview("me/shop", "12", "Faster checkout", files)
    lines = text.splitlines()
    assert lines[0] == "me/shop#12  Faster checkout"
    assert "source         1 file     +40    -10" in text
    assert "tests          1 file     +60     -0" in text
    assert "generated      1 file    +900   -850" in text
    assert text.index("── source") < text.index("── tests") < text.index("── generated")
    assert "   +40   -10  src/cart.py" in text


def test_bots_are_told_apart_from_people():
    from corral.pr import is_bot

    assert all(
        is_bot(x) for x in ("dependabot[bot]", "github-actions", "codecov", "renovate", "coderabbitai")
    )
    assert not any(is_bot(x) for x in ("alice", "bot-lover", "robotics-team"))


def test_the_conversation_shows_people_in_order_and_counts_the_bots():
    from corral.pr import Message, conversation

    messages = [
        Message("codecov", "Coverage 91% (+0.2%)", "2026-12-28T10:00:00Z"),
        Message("bob", "Why a new cache here?\nThe old one is fine.", "2026-12-28T09:00:00Z"),
        Message("alice", "", "2026-12-28T11:00:00Z", review="APPROVED"),
        Message("github-actions", "Deployed preview", "2026-12-28T10:30:00Z"),
    ]
    text = conversation(messages)
    assert text.splitlines()[0].startswith("── conversation: 2 from people · 2 from bots, hidden ─")
    assert text.index("bob") < text.index("alice")  # oldest first
    assert "  bob\n    Why a new cache here?\n    The old one is fine." in text
    assert "  alice · approved" in text
    assert "codecov" not in text and "Deployed" not in text


def test_no_conversation_yet():
    from corral.pr import conversation

    assert conversation([]).startswith("── conversation: none yet")


def test_an_empty_commented_review_isnt_shown_it_says_nothing():
    from corral.pr import Message, conversation

    text = conversation([Message("bob", "", "2026-12-28T09:00:00Z", review="COMMENTED"),
                         Message("ann", "", "2026-12-28T10:00:00Z", review="APPROVED")])  # fmt: skip
    assert "bob" not in text and "ann · approved" in text and "1 from people" in text


DIFF = """diff --git a/src/cart.py b/src/cart.py
--- a/src/cart.py
+++ b/src/cart.py
@@ -1 +1 @@
-x = 1
+x = 2
diff --git a/uv.lock b/uv.lock
--- a/uv.lock
+++ b/uv.lock
@@ -1 +1 @@
-old
+new
"""


def test_the_agent_reads_the_diff_without_generated_files():
    from corral.pr import trim_diff

    text = trim_diff(DIFF, max_bytes=10_000)
    assert "+x = 2" in text and "+new" not in text  # the source's change, not the lockfile's
    assert "left out: 1 generated file (uv.lock)" in text


def test_a_huge_diff_is_cut_and_says_so():
    from corral.pr import trim_diff

    text = trim_diff(DIFF, max_bytes=60)
    assert len(text.encode()) < 200 and "cut: the diff is longer" in text


def test_the_prompt_asks_for_a_structural_overview_not_nitpicks():
    from corral.pr import explain_prompt

    prompt = explain_prompt("me/shop", "12", "Faster checkout")
    assert "me/shop#12" in prompt and "Faster checkout" in prompt
    for asked in ("what it changes", "where the risk is", "read first"):
        assert asked in prompt
    assert "not a line-by-line review" in prompt
