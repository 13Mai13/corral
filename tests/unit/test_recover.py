import json
import os

import pytest

from corral import keys, paths, recover


def _transcript(root, project, sid, cwd, entry="cli", title="", mtime=None):
    d = root / project
    d.mkdir(parents=True, exist_ok=True)
    rows = [
        {"type": "permission-mode", "sessionId": sid},
        {
            "type": "user",
            "cwd": cwd,
            "entrypoint": entry,
            "sessionId": sid,
            "timestamp": "2026-12-15T10:00:00Z",
        },
    ]
    if title:
        rows.append({"type": "ai-title", "aiTitle": title, "sessionId": sid})
    f = d / f"{sid}.jsonl"
    f.write_text("\n".join(json.dumps(r) for r in rows) + "\n")
    if mtime:
        os.utime(f, (mtime, mtime))
    return f


@pytest.fixture
def projects(tmp_path, monkeypatch):
    root = tmp_path / "projects"
    root.mkdir()
    monkeypatch.setattr(paths, "PROJECTS_DIR", root)
    return root


def test_closed_sessions_newest_first_skipping_live_print_and_missing_dirs(projects, tmp_path):
    work = tmp_path / "work"
    work.mkdir()
    _transcript(projects, "p", "old", str(work), title="old one", mtime=1000)
    _transcript(projects, "p", "new", str(work), title="new one", mtime=3000)
    _transcript(projects, "p", "live", str(work), mtime=4000)
    _transcript(projects, "p", "print", str(work), entry="sdk-cli", mtime=5000)
    _transcript(projects, "p", "gone", str(tmp_path / "deleted"), mtime=6000)
    sub = projects / "p" / "new" / "subagents"
    sub.mkdir(parents=True)
    (sub / "agent-1.jsonl").write_text(json.dumps({"cwd": str(work)}) + "\n")

    got = recover.closed_sessions({"live"})
    assert [c.session_id for c in got] == ["new", "old"]
    assert got[0].label == "new one" and got[0].cwd == str(work)


def test_label_falls_back_to_folder(projects, tmp_path):
    work = tmp_path / "my-repo"
    work.mkdir()
    _transcript(projects, "p", "s1", str(work))
    assert recover.closed_sessions(set())[0].label == "my-repo"


def test_restorable_skips_live_duplicates_and_missing_dirs(tmp_path):
    entries = [
        {"id": "a", "cwd": str(tmp_path), "name": "A"},
        {"id": "a", "cwd": str(tmp_path), "name": "A again"},
        {"id": "b", "cwd": str(tmp_path), "name": "B"},
        {"id": "c", "cwd": str(tmp_path / "nope"), "name": "C"},
        "junk",
    ]
    assert [e["id"] for e in recover.restorable(entries, {"b"})] == ["a"]


def test_next_open_keeps_vanished_sessions_for_a_grace_period():
    gone: dict[str, float] = {}
    a, b = {"id": "a", "cwd": "/x", "name": "A"}, {"id": "b", "cwd": "/x", "name": "B"}
    assert recover.next_open([a, b], [a], gone, now=100) == [a, b]  # b just vanished
    assert recover.next_open([a, b], [a], gone, now=103) == [a, b]  # still in grace
    assert recover.next_open([a, b], [a], gone, now=106) == [a]  # gone for good
    assert gone == {}


def test_next_open_forgets_grace_when_session_comes_back():
    gone: dict[str, float] = {}
    a = {"id": "a", "cwd": "/x", "name": "A"}
    recover.next_open([a], [], gone, now=100)
    recover.next_open([a], [a], gone, now=101)
    assert gone == {}


def test_keys_are_single_presses():
    assert keys.action_for("space") == "open"
    assert keys.action_for("enter") == "open"
    assert keys.action_for("u") == "recover"
    assert keys.action_for("tab") == "next_waiting"
    assert keys.action_for("g") == "github"
    assert keys.action_for("q") is None
    assert all(len(k) == 1 or k.isidentifier() or "+" in k for k in keys.KEYMAP)


def test_smartcase_matching():
    assert keys.matches("side", "Sidebar plugin")
    assert not keys.matches("Side", "sidebar plugin")
    assert not keys.matches("", "anything")


def _s(sid, started):
    from corral.sessions import Session

    return Session(
        pid=started,
        session_id=sid,
        cwd="/x",
        name=sid,
        name_source="",
        status="idle",
        started_at=started,
        status_updated_at=0,
    )


def test_ordered_puts_arranged_first_and_new_ones_after_by_start():
    from corral.sessions import ordered

    got = ordered([_s("a", 1), _s("b", 2), _s("c", 3), _s("d", 4)], ["c", "a", "gone"])
    assert [s.session_id for s in got] == ["c", "a", "b", "d"]


def test_moved_swaps_and_clamps_at_the_ends():
    from corral.sessions import moved

    assert moved(["a", "b", "c"], "b", -1) == ["b", "a", "c"]
    assert moved(["a", "b", "c"], "b", 1) == ["a", "c", "b"]
    assert moved(["a", "b", "c"], "a", -1) == ["a", "b", "c"]
    assert moved(["a", "b", "c"], "c", 1) == ["a", "b", "c"]
    assert moved(["a", "b"], "zz", 1) == ["a", "b"]


def test_shift_j_k_move_sessions():
    assert keys.action_for("J") == "move_down"
    assert keys.action_for("K") == "move_up"


def test_v_previews_the_selected_session():
    assert keys.action_for("v") == "preview"


def test_pinned_sessions_come_first_in_pin_order_then_the_arranged_order():
    from corral.sessions import ordered

    sessions = [_s("a", 1), _s("b", 2), _s("c", 3), _s("d", 4)]
    got = ordered(sessions, order=["b", "a"], pins=["d", "c"])
    assert [s.session_id for s in got] == ["d", "c", "b", "a"]
    assert [s.session_id for s in ordered(sessions, order=["b"], pins=["gone"])] == ["b", "a", "c", "d"]


def test_clone_names_take_the_next_free_number():
    from corral.core import clone_name

    assert clone_name("api fix", set()) == "api fix 2"
    assert clone_name("api fix", {"api fix 2", "api fix 3"}) == "api fix 4"
    assert clone_name("api fix 2", {"api fix", "api fix 2"}) == "api fix 3"
    assert clone_name("v2", set()) == "v2 2"  # a name that merely ends in a digit
