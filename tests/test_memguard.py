"""The memory guard for the heavy local jobs (roaddraft.memguard, 2026-12-01)."""
from __future__ import annotations

import fcntl
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

import pytest

from roaddraft import memguard

SRC = Path(__file__).resolve().parents[1] / "src"


@pytest.fixture(autouse=True)
def _quiet(tmp_path, monkeypatch):
    """The guard on, its log and locks in the test's folder, no notifications."""
    monkeypatch.setenv("ROADDRAFT_MEMGUARD", "1")
    monkeypatch.setattr(memguard, "LOG", tmp_path / "memguard.log")
    monkeypatch.setattr(memguard, "LOCKS", tmp_path / "locks")
    monkeypatch.setattr(memguard.sys, "platform", "test")  # no osascript


def _state(pid: int) -> str:
    return subprocess.run(["ps", "-o", "state=", "-p", str(pid)], capture_output=True,
                          text=True).stdout.strip()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _until(test, seconds=15.0) -> bool:
    deadline = time.time() + seconds
    while time.time() < deadline:
        if test():
            return True
        time.sleep(0.05)
    return False


def test_free_memory_reads_on_this_machine():
    room = memguard.free_gb()
    assert room is None or 0 <= room < 4096


def test_workers_are_fitted_to_free_memory():
    fit = memguard.fit_workers
    assert fit(5, free=lambda: 7.2) == 5          # (7.2 - 3) / 0.75 = 5.6
    assert fit(5, free=lambda: 4.6) == 2
    assert fit(5, free=lambda: 1.0) == 1          # never under one
    assert fit(5, free=lambda: None) == 5         # memory unknown: as asked
    assert fit(1, free=lambda: 0.1) == 1


def test_the_guard_can_be_turned_off(monkeypatch):
    monkeypatch.setenv("ROADDRAFT_MEMGUARD", "0")
    assert memguard.fit_workers(5, free=lambda: 0.5) == 5
    assert memguard.wait_for_memory(free=lambda: 0.5) == 0.0
    assert memguard.hold_lock("x") is None
    assert memguard.guard() is None


def test_a_job_waits_for_memory_to_start():
    levels = iter([1.0, 2.0, 5.0])
    slept = []
    waited = memguard.wait_for_memory(4.0, "job", free=lambda: next(levels),
                                      sleep=slept.append, every=10.0)
    assert waited == 20.0 and slept == [10.0, 10.0]
    assert "waiting for 4 GB" in memguard.LOG.read_text()


def test_one_holder_of_a_lock_at_a_time():
    held = memguard.hold_lock("suite", "first")
    path = memguard.LOCKS / "suite.lock"
    assert "first" in path.read_text()
    probe = ("import fcntl, sys\nf = open(sys.argv[1], 'a+')\ntry:\n"
             "    fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)\nexcept BlockingIOError:\n"
             "    sys.exit(1)\n")
    assert subprocess.run([sys.executable, "-c", probe, str(path)]).returncode == 1
    held.close()
    assert subprocess.run([sys.executable, "-c", probe, str(path)]).returncode == 0


# A job that starts a child and waits: the watcher must see both.
JOB = ("import subprocess, sys, time\n"
       "c = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(300)'])\n"
       "print(c.pid, flush=True)\ntime.sleep(300)\n")


def _job():
    job = subprocess.Popen([sys.executable, "-c", JOB], stdout=subprocess.PIPE, text=True)
    child = int(job.stdout.readline())
    return job, child


def _watching(job, level, **kw):
    out = {}
    thread = threading.Thread(target=lambda: out.setdefault(
        "why", memguard.watch(job.pid, "test job", free=lambda: level[0], every=0.05, **kw)))
    thread.start()
    return thread, out


def test_the_watcher_pauses_and_resumes_a_job_and_ends_what_it_leaves():
    job, child = _job()
    level = [8.0]
    thread, out = _watching(job, level)
    try:
        level[0] = 1.0                                     # under PAUSE_GB
        assert _until(lambda: _state(job.pid).startswith("T") and _state(child).startswith("T"))
        level[0] = 3.0                                     # at RESUME_GB and over
        assert _until(lambda: not _state(job.pid).startswith("T")
                      and not _state(child).startswith("T"))
        job.kill()
        job.wait()                                         # the child is left under launchd
        thread.join(15)
        assert out.get("why") == "ended"
        assert _until(lambda: not _alive(child))
    finally:
        for pid in (job.pid, child):
            if _alive(pid):
                os.kill(pid, signal.SIGKILL)
    log = memguard.LOG.read_text()
    assert "paused 2 process(es)" in log and "going on" in log and "left running" in log


def test_the_watcher_ends_a_job_that_stays_out_of_memory(monkeypatch):
    monkeypatch.setattr(memguard, "KILL_AFTER", 0.2)
    job, child = _job()
    level = [0.3]                                          # under KILL_GB
    thread, out = _watching(job, level, sleep=lambda s: time.sleep(min(s, 0.05)))
    try:
        thread.join(15)
        assert out.get("why") == "killed"
        job.wait(10)
        assert _until(lambda: not _alive(child))
    finally:
        for pid in (job.pid, child):
            if _alive(pid):
                os.kill(pid, signal.SIGKILL)
    assert "ended it so the Mac does not run out of memory" in memguard.LOG.read_text()


def test_a_guarded_job_starts_one_watcher_that_ends_with_it(tmp_path):
    env = {k: v for k, v in os.environ.items() if k != memguard.GUARDED}
    env.update(PYTHONPATH=str(SRC), ROADDRAFT_HOME=str(tmp_path), ROADDRAFT_MEMGUARD="1")
    code = ("import os\nfrom roaddraft import memguard\nw = memguard.guard('t')\n"
            "assert memguard.guard('again') is None\n"
            "print(w.pid, os.environ[memguard.GUARDED] == str(os.getpid()), flush=True)\n")
    done = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True,
                          text=True, timeout=60)
    assert done.returncode == 0, done.stderr
    watcher, shared = done.stdout.split()
    assert shared == "True"
    assert _until(lambda: not _alive(int(watcher)), 20)


def test_run_waits_and_returns_the_exit_code(monkeypatch):
    monkeypatch.setattr(memguard, "free_gb", lambda: None)
    monkeypatch.setattr(memguard, "_start_watcher", lambda pid, what: None)
    assert memguard.main(["run", "--", sys.executable, "-c", "raise SystemExit(3)"]) == 3
