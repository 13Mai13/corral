"""TOAGENT: comments in the code, for the session's agent: finding them, and what's sent."""

from corral.review import Comment, find_comments, message

PY = """import json

# TOAGENT: use a dataclass here, not a dict
def load(path):
    return json.load(open(path))

def save(x): ...
"""


def test_a_marked_comment_with_the_block_it_sits_on():
    (c,) = find_comments({"app/store.py": PY})
    assert (c.path, c.line, c.text) == ("app/store.py", 3, "use a dataclass here, not a dict")
    assert c.block == ["def load(path):", "    return json.load(open(path))"]  # up to the blank line


def test_any_comment_syntax_counts():
    files = {
        "a.ts": "  // TOAGENT: no any\nlet x: any = 1\n",
        "b.sql": "-- TOAGENT: index this\nselect 1;\n",
        "c.html": "<!-- TOAGENT: use a button -->\n<div onclick=go()>\n",
        "d.c": "/* TOAGENT: free it */\nchar *p = malloc(4);\n",
    }
    assert [(c.path, c.text) for c in find_comments(files)] == [
        ("a.ts", "no any"), ("b.sql", "index this"), ("c.html", "use a button"), ("d.c", "free it"),
    ]  # fmt: skip


def test_the_marker_is_yours_to_choose_and_must_be_in_a_comment():
    text = "# AGENT, please: shorter\nx = 1\nname = 'TOAGENT: not a comment'\n"
    assert find_comments({"f.py": text}) == []  # the default marker isn't there as a comment
    (c,) = find_comments({"f.py": text}, marker="AGENT, please:")
    assert c.text == "shorter"


def test_the_message_names_each_place_shows_the_code_and_says_to_remove_the_markers():
    comments = [
        Comment("app/store.py", 3, "use a dataclass here, not a dict", ["def load(path):"]),
        Comment("web/a.ts", 12, "no any", []),
    ]
    text = message(comments, marker="TOAGENT:")
    assert text.startswith("Review comments on your changes (2).")
    assert "1. app/store.py:3: use a dataclass here, not a dict\n   def load(path):" in text
    assert "2. web/a.ts:12: no any" in text
    assert "delete its `TOAGENT:` comment line" in text


def test_the_message_says_the_markers_must_never_be_committed():
    text = message([Comment("a.py", 1, "x", [])], marker="TOAGENT:")
    assert "These `TOAGENT:` lines must never be committed" in text
