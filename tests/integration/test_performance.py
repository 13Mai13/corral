"""With many sessions, a look (what the sidebar does every second) must stay quick. The
sessions are light ones (see the `many` fixture), so 50 of them cost nothing to start."""

import os
import statistics
import time

import pytest

from corral import core

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(
        bool(os.environ.get("PYTEST_XDIST_WORKER")),
        reason="timing: run alone (uv run pytest tests/integration/test_performance.py), not beside other tests",
    ),
]


def look_time() -> float:
    """Median seconds for one look, as the sidebar takes every second (after a warm-up)."""
    core.snapshot()
    times = []
    for _ in range(5):
        start = time.perf_counter()
        core.snapshot()
        times.append(time.perf_counter() - start)
    return statistics.median(times)


@pytest.mark.parametrize("n, budget", [(10, 0.3), (25, 0.4), (50, 0.6)])
def test_a_look_stays_quick_with_many_sessions(corral, many, n, budget):
    many(n)
    assert len(core.snapshot().sessions) == n
    took = look_time()
    print(f"\n{n} sessions: {took * 1000:.0f} ms per look")
    assert took < budget, f"{n} sessions: a look took {took:.2f}s (budget {budget}s)"
