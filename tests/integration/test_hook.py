"""The Claude Code hook (plugin/hooks/event.sh): what it records from the JSON Claude sends."""

import json
import subprocess
from pathlib import Path

import pytest

from corral import paths

pytestmark = pytest.mark.integration

HOOK = Path(__file__).resolve().parents[2] / "plugin" / "hooks" / "event.sh"


def run_hook(payload: dict) -> dict | None:
    subprocess.run(["sh", str(HOOK)], input=json.dumps(payload), text=True, check=True, timeout=10)
    try:
        return json.loads((paths.EVENTS_DIR / f"{payload['session_id']}.json").read_text())
    except FileNotFoundError:
        return None


def test_a_tool_about_to_run_is_recorded_with_what_it_runs():
    event = run_hook({"session_id": "s1", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                      "tool_input": {"command": "pytest -x tests/checkout", "description": "Run tests"}})  # fmt: skip
    assert (event["event"], event["tool"], event["detail"]) == (
        "PreToolUse",
        "Bash",
        "pytest -x tests/checkout",
    )


def test_file_tools_record_the_file():
    event = run_hook({"session_id": "s2", "hook_event_name": "PreToolUse", "tool_name": "Edit",
                      "tool_input": {"file_path": "/home/me/shop/app.py", "old_string": "a", "new_string": "b"}})  # fmt: skip
    assert (event["tool"], event["detail"]) == ("Edit", "/home/me/shop/app.py")


def test_long_details_are_cut_so_the_event_stays_small():
    event = run_hook({"session_id": "s3", "hook_event_name": "PreToolUse", "tool_name": "Bash",
                      "tool_input": {"command": "x" * 5000}})  # fmt: skip
    assert len(event["detail"]) == 120


def test_events_without_a_tool_still_record_the_event():
    event = run_hook({"session_id": "s4", "hook_event_name": "Stop"})
    assert event["event"] == "Stop" and event.get("tool") is None
