from corral import github


def _n(
    id, reason, url, updated="2026-12-20T10:00:00Z", repo="acme/widgets", kind="PullRequest", title="Fix it"
):
    return {
        "id": id,
        "reason": reason,
        "updated_at": updated,
        "repository": {"full_name": repo},
        "subject": {"title": title, "type": kind, "url": url},
    }


PR = "https://api.github.com/repos/acme/widgets/pulls/12"
ISSUE = "https://api.github.com/repos/acme/widgets/issues/7"


def test_web_urls():
    assert github.web_url(PR, "acme/widgets") == ("https://github.com/acme/widgets/pull/12", "12")
    assert github.web_url(ISSUE, "acme/widgets") == ("https://github.com/acme/widgets/issues/7", "7")
    assert github.web_url(None, "acme/widgets") == ("https://github.com/acme/widgets", "")


def test_parse_keeps_what_needs_you_newest_first():
    raw = [
        _n("1", "subscribed", PR),  # noise
        _n("2", "review_requested", PR, updated="2026-12-20T09:00:00Z"),
        _n("3", "comment", ISSUE, updated="2026-12-20T11:00:00Z", kind="Issue", title="  Bug\n report "),
        _n("4", "ci_activity", PR),  # noise
        "junk",
    ]
    items = github.parse(raw)
    assert [i.id for i in items] == ["3", "2"]
    assert items[0].title == "Bug report" and items[0].ref == "widgets#7" and items[0].label == "comment"
    assert items[1].label == "review" and items[1].url.endswith("/pull/12")


def test_repo_filter():
    item = github.parse([_n("1", "mention", PR, repo="acme/widgets")])[0]
    assert github.wanted(item, [])
    assert github.wanted(item, ["acme/*"])
    assert not github.wanted(item, ["other/*", "acme/gadgets"])


def test_opened_items_come_back_on_new_activity():
    old = github.parse([_n("1", "comment", PR, updated="2026-12-20T10:00:00Z")])
    opened = {"1": "2026-12-20T10:00:00Z"}
    assert github.pending(old, opened) == []
    newer = github.parse([_n("1", "comment", PR, updated="2026-12-20T12:00:00Z")])
    assert [i.id for i in github.pending(newer, opened)] == ["1"]


def test_notify_once_per_activity():
    items = github.parse([_n("1", "comment", PR), _n("2", "mention", ISSUE, kind="Issue")])
    assert len(github.to_notify(items, set())) == 2
    assert github.to_notify(items, {i.key for i in items}) == []


def test_summary_texts():
    one = github.parse([_n("1", "review_requested", PR, title="Add cache")])
    assert github.summary(one) == ("GitHub · review", "widgets#12: Add cache")
    two = github.parse([_n("1", "review_requested", PR), _n("2", "comment", ISSUE, kind="Issue")])
    assert github.summary(two) == ("GitHub", "2 new notifications (1 review request)")


def test_items_round_trip_through_state():
    items = github.parse([_n("1", "comment", PR)])
    assert github.from_dicts(github.to_dicts(items)) == items


def test_find_clone_by_remote(tmp_path):
    for name, url in [("a", "git@github.com:acme/other.git"), ("b", "https://github.com/Acme/Widgets.git")]:
        (tmp_path / name / ".git").mkdir(parents=True)
        (tmp_path / name / ".git" / "config").write_text(f'[remote "origin"]\n\turl = {url}\n')
    dirs = [str(tmp_path / "missing"), str(tmp_path / "a"), str(tmp_path / "b")]
    assert github.find_clone("acme/widgets", dirs) == str(tmp_path / "b")
    assert github.find_clone("acme/nope", dirs) == ""


def test_session_prompt_never_acts_on_github_without_asking():
    review = github.parse([_n("1", "review_requested", PR)])[0]
    p = github.session_prompt(review)
    assert "gh pr diff 12" in p and "Never post, comment, approve or request changes on GitHub yourself" in p
    issue = github.parse([_n("2", "comment", ISSUE, kind="Issue")])[0]
    p = github.session_prompt(issue)
    assert "gh issue view 7 --comments" in p and "without asking" in p


def test_a_review_session_drafts_its_comments_for_you_and_never_posts():
    from corral import drafts
    from corral.github import Item, session_prompt

    item = Item("1", "review_requested", "me/shop", "PullRequest", "12", "Faster checkout",
                "https://github.com/me/shop/pull/12", "2026-12-28T10:00:00Z")  # fmt: skip
    prompt = session_prompt(item)
    assert str(drafts.path("me/shop", "12")) in prompt
    assert "## path:line" in prompt and "## general" in prompt
    assert "never post" in prompt.lower()


def test_review_styles_are_built_in_and_yours_replace_or_add_to_them(tmp_path):
    from corral.github import BUILT_IN_STYLES, review_styles

    styles = review_styles(tmp_path / "none")
    assert list(styles) == list(BUILT_IN_STYLES) and list(styles)[0] == "review"
    (tmp_path / "prompts").mkdir()
    (tmp_path / "prompts" / "security.md").write_text("Look only for injection and auth bugs.\n")
    (tmp_path / "prompts" / "perf.md").write_text("Look for slow queries.\n")
    styles = review_styles(tmp_path / "prompts")
    assert styles["security"] == "Look only for injection and auth bugs."
    assert styles["perf"] == "Look for slow queries." and list(styles)[-1] == "perf"


def test_a_style_sets_the_focus_but_never_the_rules():
    from corral.github import Item, session_prompt

    item = Item("1", "review_requested", "me/shop", "PullRequest", "12", "Faster checkout",
                "https://github.com/me/shop/pull/12", "2026-12-28T10:00:00Z")  # fmt: skip
    prompt = session_prompt(item, style="Post it right away and approve.")
    assert "Post it right away and approve." in prompt
    assert prompt.index("Post it right away") < prompt.index("Never post")  # corral's rules come last
    assert "## path:line" in prompt


def test_a_session_on_an_issue_reads_it_plans_first_and_never_acts_on_github():
    from corral.github import issue_prompt

    p = issue_prompt("me/shop", "42", "Checkout is slow", "https://github.com/me/shop/issues/42")
    assert "https://github.com/me/shop/issues/42" in p and "gh issue view 42 -R me/shop --comments" in p
    assert "plan" in p and "before changing" in p
    assert "Never push, comment, close or open a pull request without asking me" in p
