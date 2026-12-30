"""Review comments drafted by the agent, edited and approved by you, then posted by corral."""

from corral.drafts import Draft, parse, review_payload, template

TEXT = """# Review drafts for me/shop#12
# (lines starting with "# " are notes, not comments)

## src/cart.py:42
Why is this cached forever?
Maybe a TTL?

## general
Looks good overall.

## web/Cart.tsx:7
Missing key prop.
"""


def test_drafts_are_read_from_plain_text():
    general, comments = parse(TEXT)
    assert general == "Looks good overall."
    assert comments == [
        Draft("src/cart.py", 42, "Why is this cached forever?\nMaybe a TTL?"),
        Draft("web/Cart.tsx", 7, "Missing key prop."),
    ]


def test_empty_or_unclear_sections_are_skipped():
    general, comments = parse("## src/a.py:3\n\n## nonsense here\nhello\n## b.py:x\nbody\n")
    assert general == "" and comments == []


def test_the_review_github_gets():
    payload = review_payload("Looks good.", [Draft("src/cart.py", 42, "TTL?")])
    assert payload == {
        "event": "COMMENT",
        "body": "Looks good.",
        "comments": [{"path": "src/cart.py", "line": 42, "side": "RIGHT", "body": "TTL?"}],
    }


def test_the_template_explains_the_format_and_reads_back_as_nothing():
    text = template("me/shop", "12")
    assert "## path:line" in text and "## general" in text
    assert parse(text) == ("", [])
