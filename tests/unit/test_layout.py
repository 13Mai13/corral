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


def test_a_sort_reorders_rows_but_keeps_pinned_on_top_and_numbers_attached():
    from corral.layout import sort_key

    pinned = st("p", "x", "idle")
    pinned.pinned = True
    sessions = [st("idle", "x", "idle"), pinned, st("work", "x", "working"), st("ask", "x", "permission"),
                st("done", "x", "waiting")]  # fmt: skip
    rows = layout(sessions, False, set(), sort=sort_key("needs you", costs={}))
    assert [(r.session.display_name, r.number) for r in rows] == [
        ("p", 2), ("ask", 4), ("done", 5), ("work", 3), ("idle", 1),
    ]  # fmt: skip


def test_sorting_by_spend_and_by_recent_activity():
    from corral.layout import sort_key

    a, b, c = st("a", "x", "idle"), st("b", "x", "idle"), st("c", "x", "idle")
    for s_, sid, last in ((a, "A", 10.0), (b, "B", 30.0), (c, "C", 20.0)):
        s_.session_id, s_.last_active = sid, last
    by_spend = layout([a, b, c], False, set(), sort=sort_key("spend", costs={"A": 5.0, "C": 9.0}))
    assert [r.session.display_name for r in by_spend] == ["c", "a", "b"]
    recent = layout([a, b, c], False, set(), sort=sort_key("recent", costs={}))
    assert [r.session.display_name for r in recent] == ["b", "c", "a"]
    assert sort_key("your order", costs={}) is None


def test_tags_are_the_hash_words_in_a_note():
    from corral.layout import tags

    assert tags("waiting on design review #blocked #Q4") == ["blocked", "q4"]
    assert tags("issue #12 needs a #review-pass") == ["review-pass"]  # '#12' is an issue number
    assert tags("") == [] and tags("no tags here") == []


def test_every_key_action_has_a_palette_entry_with_its_key():
    from corral import keys

    entries = keys.palette_entries()
    actions = {a for a in keys.KEYMAP.values() if a not in keys.NOT_IN_PALETTE}
    assert {e.action for e in entries} == actions  # nothing missing, nothing extra
    pin = next(e for e in entries if e.action == "pin")
    assert pin.title == "Pin to the top / unpin" and pin.key == "s"


def test_needs_you_is_a_queue_longest_waiting_first_asking_or_done():
    from corral.layout import sort_key

    a, b, c = (
        st("asked 2m ago", "x", "permission"),
        st("done 5m ago", "x", "waiting"),
        st("done now", "x", "waiting"),
    )
    a.state_since, b.state_since, c.state_since = 880.0, 700.0, 1000.0
    rows = layout([c, a, b, st("busy", "x", "working")], False, set(), sort=sort_key("needs you", costs={}))
    assert [r.session.display_name for r in rows] == ["done 5m ago", "asked 2m ago", "done now", "busy"]


def test_sessions_in_the_same_checkout_are_flagged_worktrees_are_not():
    from corral.layout import shared_checkouts

    def at(sid, cwd):
        return SimpleNamespace(session_id=sid, cwd=cwd)

    roots = {"/w/shop": "/w/shop", "/w/shop/web": "/w/shop", "/w/shop.worktrees/fix": "/w/shop.worktrees/fix"}
    sessions = [at("a", "/w/shop"), at("b", "/w/shop/web"), at("c", "/w/shop.worktrees/fix"),
                at("d", "/tmp/notes"), at("e", "/tmp/notes"), at("f", "/tmp/other")]  # fmt: skip
    assert shared_checkouts(sessions, roots.get) == {"a", "b", "d", "e"}
