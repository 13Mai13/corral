"""The package as users get it: built, installed into a clean environment, and run."""

import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(scope="module")
def installed(tmp_path_factory):
    """Build the wheel and install it into a fresh virtualenv; return that venv's bin folder."""
    if not shutil.which("uv"):
        pytest.skip("needs uv")
    work = tmp_path_factory.mktemp("package")
    subprocess.run(
        ["uv", "build", "--wheel", "-o", str(work / "dist"), str(ROOT)], check=True, capture_output=True
    )
    wheel = next((work / "dist").glob("corral_agents-*.whl"))
    subprocess.run(["uv", "venv", "-q", str(work / "venv")], check=True, capture_output=True)
    python = work / "venv" / "bin" / "python"
    subprocess.run(
        ["uv", "pip", "install", "-q", "--python", str(python), str(wheel)], check=True, capture_output=True
    )
    return work / "venv" / "bin"


def run(bin_dir, *args, timeout=60):
    return subprocess.run([str(bin_dir / args[0]), *args[1:]], capture_output=True, text=True, timeout=timeout,
                          cwd="/", env={**os.environ, "PYTHONSAFEPATH": "1"})  # fmt: skip


def test_the_installed_package_has_all_its_commands(installed):
    for command in ("corral", "corral-ctl", "corral-sidebar"):
        assert (installed / command).exists(), command
    assert "corral doctor" in run(installed, "corral", "--help").stdout


def test_the_installed_package_runs_doctor(installed):
    result = run(installed, "corral", "doctor")
    assert "corral doctor" in result.stdout and "Traceback" not in result.stdout + result.stderr


def test_the_installed_package_runs_the_demo(installed):
    result = run(installed, "corral", "--demo", "--no-attach")
    world = re.search(r"demo world: (\S+)", result.stdout)
    assert result.returncode == 0 and world, result.stdout + result.stderr
    socket = f"{world.group(1)}/tmux/tmux-{os.getuid()}/default"
    subprocess.run(["tmux", "-S", socket, "kill-server"], capture_output=True)
    shutil.rmtree(world.group(1), ignore_errors=True)
