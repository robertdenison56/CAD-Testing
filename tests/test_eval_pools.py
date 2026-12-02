"""Worker pools end with the process that started them (roaddraft.eval.pools, 2026-12-01)."""
from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from roaddraft.eval import pools

SRC = Path(__file__).resolve().parents[1] / "src"

# A parent that starts a pool, gets one worker's pid, prints it and dies without shutting
# the pool down, as a killed run does.
PARENT = """
import os, sys
from roaddraft.eval import pools
kind = sys.argv[1]
if kind == "process":
    pool = pools.process_pool(1)
    pid = pool.submit(os.getpid).result(timeout=60)
else:
    pool = pools.spawn_pool(1)
    pid = pool.apply(os.getpid)
print(pid, flush=True)
os._exit(0)
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


@pytest.mark.parametrize("kind", ["process", "spawn"])
def test_a_worker_ends_when_its_parent_dies(kind):
    env = {**os.environ, "PYTHONPATH": str(SRC)}
    done = subprocess.run([sys.executable, "-c", PARENT, kind], env=env, capture_output=True,
                          text=True, timeout=120)
    assert done.returncode == 0, done.stderr
    worker = int(done.stdout.split()[-1])
    deadline = time.time() + 10 * pools.WATCH_EVERY + 5
    while _alive(worker) and time.time() < deadline:
        time.sleep(0.2)
    if _alive(worker):
        os.kill(worker, 9)
        pytest.fail(f"worker {worker} outlived its parent")


def test_a_pool_still_works():
    with pools.process_pool(2) as pool:
        assert sorted(pool.map(abs, [-2, -1, 3])) == [1, 2, 3]
    with pools.spawn_pool(2) as pool:
        assert sorted(pool.map(abs, [-2, -1, 3])) == [1, 2, 3]
