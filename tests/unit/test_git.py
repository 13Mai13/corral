from corral.gitstate import GitState, label, parse_status


def test_branch_and_changes_from_git_status():
    assert parse_status("## main...origin/main\n") == GitState("main", False)
    assert parse_status("## fix-login...origin/fix-login [ahead 1]\n M app.py\n") == GitState(
        "fix-login", True, files=1
    )
    assert parse_status("## main\n?? new_file.py\n") == GitState("main", True, files=1)  # untracked counts
    assert parse_status("## No commits yet on main\n") == GitState("main", False)
    assert parse_status("## HEAD (no branch)\n") == GitState("detached", False)


def test_the_label_names_the_branch_only_when_it_isnt_the_default():
    assert label("corral", GitState("main", False)) == "corral"
    assert label("corral", GitState("main", True)) == "corral*"
    assert label("shop", GitState("fix-login", True)) == "shop:fix-login*"
    assert label("shop", GitState("master", False)) == "shop"
    assert label("notes", None) == "notes"  # not a git repo


def test_changes_are_counted_in_files_and_lines():
    from corral.gitstate import parse_numstat

    assert parse_numstat("40\t10\tsrc/cart.py\n3\t0\tREADME.md\n-\t-\tlogo.png\n") == (
        43,
        10,
    )  # binary: no lines
    assert parse_numstat("") == (0, 0)


def test_the_label_says_how_much_changed():
    assert (
        label("shop", GitState("fix-login", True, files=3, added=40, removed=10))
        == "shop:fix-login* 3f +40 −10"
    )
    assert label("notes", GitState("main", True, files=1)) == "notes* 1f"  # a new file: no lines counted yet
    assert label("shop", GitState("main", False)) == "shop"


def test_the_github_repo_from_a_remote_url():
    from corral.gitstate import github_repo_from_url

    for url in ("git@github.com:me/shop.git", "https://github.com/me/shop", "https://github.com/me/shop.git",
                "ssh://git@github.com/me/shop.git", "git@github.com:me/shop"):  # fmt: skip
        assert github_repo_from_url(url) == "me/shop", url
    assert github_repo_from_url("git@gitlab.com:me/shop.git") is None  # not GitHub
    assert github_repo_from_url("") is None
