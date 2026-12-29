from corral import core, keys, launch, paths


def test_bindings_only_apply_inside_the_session_and_pass_through_elsewhere():
    cmds = launch.key_bindings("corral", "/x/corral-ctl")
    keys = [c[2] for c in cmds]
    assert keys[:7] == ["M-Space", "M-Tab", "M-.", "M-,", "M-z", "M-u", "M-g"]
    assert keys[7:] == [f"M-{n}" for n in range(1, 10)]
    for c in cmds:
        assert c[3:6] == ["if", "-F", "#{==:#{session_name},corral}"]
        assert c[7] == f"send-keys {c[2]}"


def test_bindings_skip_alt_keys_claude_uses():
    keys = {c[2] for c in launch.key_bindings("corral", "ctl")}
    assert not keys & {"M-b", "M-f", "M-d", "M-Enter", "M-p", "M-t"}


def test_toggle_passes_the_active_pane():
    cmd = next(c for c in launch.key_bindings("corral", "/x/corral-ctl") if c[2] == "M-Space")
    assert cmd[6] == "run-shell -b '/x/corral-ctl toggle #{pane_id}'"


def test_recent_dirs_lists_project_dir_children(tmp_path, monkeypatch):
    (tmp_path / "proj" / "a").mkdir(parents=True)
    (tmp_path / "proj" / ".hidden").mkdir()
    monkeypatch.setattr(paths, "HISTORY_FILE", tmp_path / "none.jsonl")
    monkeypatch.setattr(paths, "PROJECT_DIRS", [str(tmp_path / "proj"), str(tmp_path / "missing")])
    assert core.recent_dirs() == [str(tmp_path / "proj" / "a")]


def test_your_global_keys_are_bound_instead_of_the_defaults():
    mine = {k: a for k, a in keys.GLOBAL_KEYS.items() if a != "zoom"} | {"M-m": "zoom"}
    cmds = launch.key_bindings("corral", "/x/corral-ctl", mine)
    zoom = next(c for c in cmds if c[2] == "M-m")
    assert zoom[6] == "run-shell -b '/x/corral-ctl zoom'"
    assert "M-z" not in {c[2] for c in cmds}


def test_outside_corral_a_key_does_what_you_had_bound_it_to():
    cmds = launch.key_bindings("corral", "ctl", keep={"M-Space": 'display-message "mine"'})
    space = next(c for c in cmds if c[2] == "M-Space")
    assert space[7] == 'display-message "mine"'
    tab = next(c for c in cmds if c[2] == "M-Tab")
    assert tab[7] == "send-keys M-Tab"  # nothing of yours: the key goes to the program


def test_reading_your_binding_from_tmux_list_keys():
    line = 'bind-key    -T root M-Space display-message "my own Alt+Space"'
    assert launch.bound_command(line) == 'display-message "my own Alt+Space"'
    assert launch.bound_command('bind-key -r -N "zoom it" -T root M-z resize-pane -Z') == "resize-pane -Z"
    assert launch.bound_command("") is None
