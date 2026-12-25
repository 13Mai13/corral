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
