"""Desktop notifications carry text from outside (PR and issue titles): it must stay text."""

from corral import app

HOSTILE = 'Fix "quotes" & (do shell script "touch /tmp/pwned") & "'


def test_a_title_can_never_become_part_of_the_notification_script(notifications, wait_for):
    app.notify_mac("GitHub · review", HOSTILE)
    sent = wait_for(notifications, what="the notification")
    osascript = sent[0]
    assert osascript[0] == "osascript"
    script = " ".join(a for a in osascript[1:] if a not in ("GitHub · review", HOSTILE))
    assert "do shell script" not in script  # the hostile text is not in the script…
    assert HOSTILE in osascript and "GitHub · review" in osascript  # …it's passed as plain arguments


def test_notifications_pass_title_and_text_through_unchanged(notifications, wait_for):
    app.notify_mac("Claude spend", "$240.00 of $300 today (80%)")
    sent = wait_for(notifications, what="the notification")
    assert sent[0][-2:] == ["Claude spend", "$240.00 of $300 today (80%)"]


def test_a_popup_title_can_never_run_a_tmux_format():
    from corral.core import popup_title

    assert (
        popup_title("preview: #(touch /tmp/pwned) #{pane_id}")
        == " preview: ##(touch /tmp/pwned) ##{pane_id} "
    )
    assert popup_title("api rate limiter") == " api rate limiter "


def test_without_terminal_notifier_it_is_the_plain_notification():
    argv = app.notify_argv("✅ api finished", "ready for you", open_cmd="corral-ctl show %5", notifier=None)
    assert argv[0] == "osascript" and argv[-2:] == ["✅ api finished", "ready for you"]


def test_with_terminal_notifier_a_click_runs_the_open_command():
    argv = app.notify_argv(
        "✅ api finished", "ready for you", open_cmd="corral-ctl show %5", notifier="/bin/tn"
    )
    assert argv[0] == "/bin/tn"
    opts = dict(zip(argv[1::2], argv[2::2], strict=True))
    assert opts["-title"] == "✅ api finished" and opts["-message"] == "ready for you"
    assert opts["-execute"] == "corral-ctl show %5"


def test_a_click_also_brings_the_terminal_forward_when_corral_knows_which():
    argv = app.notify_argv("t", "m", open_cmd="x", notifier="tn", activate="com.mitchellh.ghostty")
    assert dict(zip(argv[1::2], argv[2::2], strict=True))["-activate"] == "com.mitchellh.ghostty"


def test_text_that_looks_like_an_option_stays_text():
    argv = app.notify_argv("-execute", "-execute rm -rf ~", open_cmd=None, notifier="tn")
    opts = dict(zip(argv[1::2], argv[2::2], strict=True))
    assert opts["-title"].strip("\u200b") == "-execute" and not opts["-title"].startswith("-")
    assert not opts["-message"].startswith("-")
    assert "-execute" not in argv[1::2]  # no click action was asked for


def test_the_open_command_names_the_pane_safely():
    assert app.open_command("%12")[-2:] == ["show", "%12"]
    assert app.open_command("%1; rm -rf ~") is None


def test_the_sound_is_yours_or_none_and_never_part_of_the_script():
    quiet = app.notify_argv("t", "m", open_cmd=None, notifier=None, sound="")
    assert "sound name" not in " ".join(quiet)
    glass = app.notify_argv("t", "m", open_cmd=None, notifier=None, sound='Glass" & do shell script "x')
    assert glass[-3:] == ['Glass" & do shell script "x', "t", "m"]  # an argument, like title and text
    assert "do shell script" not in " ".join(glass[:-3])
    tn = app.notify_argv("t", "m", open_cmd=None, notifier="tn", sound="")
    assert "-sound" not in tn
    assert dict(zip(app.notify_argv("t", "m", None, "tn", sound="Glass")[1::2],
                    app.notify_argv("t", "m", None, "tn", sound="Glass")[2::2], strict=True))["-sound"] == "Glass"  # fmt: skip
