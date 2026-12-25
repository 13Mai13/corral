"""How the sidebar lays out sessions: a flat list, or grouped by folder with collapsible groups."""

from types import SimpleNamespace

from corral.layout import Group, Item, layout


def s(name, folder, needs=False):
    return SimpleNamespace(display_name=name, cwd=f"/work/{folder}", needs_you=needs)


SESSIONS = [s("api", "shop"), s("notes 1", "notes"), s("tests", "shop", needs=True), s("notes 2", "notes")]


def names(rows):
    return [r.session.display_name if isinstance(r, Item) else f"[{r.name}]" for r in rows]


def test_ungrouped_is_the_plain_list_numbered_in_order():
    rows = layout(SESSIONS, grouped=False, collapsed=set())
    assert names(rows) == ["api", "notes 1", "tests", "notes 2"]
    assert [r.number for r in rows] == [1, 2, 3, 4]


def test_grouped_by_folder_in_order_of_first_appearance_keeping_numbers():
    rows = layout(SESSIONS, grouped=True, collapsed=set())
    assert names(rows) == ["[shop]", "api", "tests", "[notes]", "notes 1", "notes 2"]
    assert [r.number for r in rows if isinstance(r, Item)] == [1, 3, 2, 4]  # Alt+N still means session N
    assert [(r.count, r.needs_you) for r in rows if isinstance(r, Group)] == [(2, 1), (2, 0)]


def test_a_collapsed_group_hides_its_sessions_but_not_that_they_need_you():
    rows = layout(SESSIONS, grouped=True, collapsed={"shop"})
    assert names(rows) == ["[shop]", "[notes]", "notes 1", "notes 2"]
    shop = rows[0]
    assert (shop.collapsed, shop.count, shop.needs_you) == (True, 2, 1)


def st(name, folder, state):
    return SimpleNamespace(display_name=name, cwd=f"/work/{folder}", state=state,
                           needs_you=state in ("permission", "waiting"), pinned=False)  # fmt: skip


MIXED = [
    st("a", "shop", "working"),
    st("b", "shop", "permission"),
    st("c", "notes", "idle"),
    st("d", "notes", "waiting"),
]


def test_filters_show_only_matching_sessions_keeping_their_numbers():
    needs = layout(MIXED, grouped=False, collapsed=set(), show="needs you")
    assert [(r.session.display_name, r.number) for r in needs] == [("b", 2), ("d", 4)]
    assert [r.session.display_name for r in layout(MIXED, False, set(), show="working")] == ["a"]
    assert [r.session.display_name for r in layout(MIXED, False, set(), show="idle")] == [
        "c",
        "d",
    ]  # idle and done
    assert len(layout(MIXED, False, set(), show="all")) == 4


def test_filters_apply_inside_groups_and_drop_empty_groups():
    rows = layout(MIXED, grouped=True, collapsed=set(), show="working")
    assert names(rows) == ["[shop]", "a"]
