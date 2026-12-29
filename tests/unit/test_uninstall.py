from types import SimpleNamespace

from corral import paths, uninstall


def _pane(id, session, role=""):
    return SimpleNamespace(id=id, session=session, role=role)


def test_plan_moves_agents_and_closes_only_corrals_own_panes():
    world = SimpleNamespace(
        panes=[_pane("%0", paths.TMUX_SESSION, "sidebar"), _pane("%1", paths.TMUX_SESSION),
               _pane("%2", paths.TMUX_SESSION, "placeholder"), _pane("%9", "other")],
        sessions=[SimpleNamespace(pane_id="%1")],
        ui={},
    )  # fmt: skip
    p = uninstall.plan(world)
    assert p == {"session_exists": True, "move": ["%1"], "close": ["%0", "%2"], "unguard": []}


def test_plan_without_a_corral_session():
    p = uninstall.plan(SimpleNamespace(panes=[_pane("%9", "other")], sessions=[], ui={}))
    assert p == {"session_exists": False, "move": [], "close": [], "unguard": []}


def test_describe_mentions_what_is_kept():
    text = uninstall.describe(
        {"session_exists": True, "move": ["%1"], "close": []}, keep_plugin=True, keep_state=True
    )
    assert "move 1 running session" in text and "plugin" not in text and "state folder" not in text
