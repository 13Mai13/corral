from corral.gitstate import GitState, label, parse_status


def test_branch_and_changes_from_git_status():
    assert parse_status("## main...origin/main\n") == GitState("main", False)
    assert parse_status("## fix-login...origin/fix-login [ahead 1]\n M app.py\n") == GitState(
        "fix-login", True
    )
    assert parse_status("## main\n?? new_file.py\n") == GitState("main", True)  # untracked counts
    assert parse_status("## No commits yet on main\n") == GitState("main", False)
    assert parse_status("## HEAD (no branch)\n") == GitState("detached", False)


def test_the_label_names_the_branch_only_when_it_isnt_the_default():
    assert label("corral", GitState("main", False)) == "corral"
    assert label("corral", GitState("main", True)) == "corral*"
    assert label("shop", GitState("fix-login", True)) == "shop:fix-login*"
    assert label("shop", GitState("master", False)) == "shop"
    assert label("notes", None) == "notes"  # not a git repo
