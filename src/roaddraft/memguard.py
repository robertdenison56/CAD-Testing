"""A memory guard for the heavy local jobs: the training builds and the test suite (2026-12-01).

The Mac mini has 16 GB.  On Nov 30 it panicked with its memory gone, on Dec 1 at 02:44 the
kernel killed 3,508 processes for the same reason, and at 22:40 it had to be restarted.  Each
time the load piled up: worker pools left behind by killed runs, full test runs started side by
side by several sessions (1.6-2.4 GB each), worker counts fixed in the chain scripts, all beside
Chrome, an Android emulator and Gradle.  One build worker is small (0.13-0.3 GB measured Dec 1,
no growth over 150 tasks), so the harm is in the piling up, and this guard stops that:

* a heavy job waits to start until ``START_GB`` is free (``wait_for_memory``);
* a worker pool takes only the workers that fit beside ``RESERVE_GB`` (``fit_workers``);
* a small watcher process (``guard``) reads free memory every two seconds while the job runs:
  below ``PAUSE_GB`` it stops the job and everything it started (SIGSTOP), from ``RESUME_GB``
  it lets them go on (SIGCONT).  Paused for ``KILL_AFTER`` seconds and still below ``KILL_GB``,
  it ends them: a stopped job keeps its memory, and the kernel's next step is to kill every
  process on the Mac.  When the job ends, the watcher ends whatever it left running;
* one full test suite runs at a time (``hold_lock``, from ``tests/conftest.py``).

Every wait, pause, resume and kill is written to ``~/.roaddraft/memguard.log``; a pause and a
kill also raise a macOS notification.  ``ROADDRAFT_MEMGUARD=0`` turns it all off, and each
threshold can be set as ``ROADDRAFT_<NAME>`` (``ROADDRAFT_PAUSE_GB=2``).

    python -m roaddraft.memguard status            free memory and the thresholds
    python -m roaddraft.memguard run -- CMD ...    any command, waited for and guarded
"""
from __future__ import annotations

import ctypes
import ctypes.util
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Dict, List, Optional, Tuple

GB = 1 << 30


def _knob(name: str, default: float) -> float:
    try:
        return float(os.environ.get(f"ROADDRAFT_{name}", default))
    except ValueError:
        return default


START_GB = _knob("START_GB", 4.0)      # free memory a heavy job waits for before it starts
RESERVE_GB = _knob("RESERVE_GB", 3.0)  # kept back from a pool's workers for everything else
WORKER_GB = _knob("WORKER_GB", 0.75)   # one pool worker, with room (measured 0.13-0.3)
PAUSE_GB = _knob("PAUSE_GB", 1.25)     # below this the job is stopped
RESUME_GB = _knob("RESUME_GB", 2.5)    # from this a stopped job goes on
KILL_GB = _knob("KILL_GB", 0.6)        # still below this after KILL_AFTER s stopped: ended
KILL_AFTER = _knob("KILL_AFTER", 90.0)
EVERY = 2.0                            # seconds between the watcher's looks

HOME = Path(os.environ.get("ROADDRAFT_HOME") or Path.home() / ".roaddraft")
LOG = HOME / "memguard.log"
LOCKS = HOME / "locks"
#: set in a guarded job's environment, so what it starts (pool workers, a test's
#: subprocess) shares its guard instead of starting one of its own
GUARDED = "ROADDRAFT_GUARDED"

_WATCHER: Optional[subprocess.Popen] = None
_LIBC = None


def enabled() -> bool:
    return os.environ.get("ROADDRAFT_MEMGUARD", "1") != "0"


# ---------------------------------------------------------------- reading memory

def _sysctl(name: str) -> Optional[int]:
    global _LIBC
    if _LIBC is None:
        _LIBC = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)
    value = ctypes.c_uint64(0)
    size = ctypes.c_size_t(ctypes.sizeof(value))
    if _LIBC.sysctlbyname(name.encode(), ctypes.byref(value), ctypes.byref(size), None, 0):
        return None
    return value.value  # an int lands in the low bytes (little-endian)


def free_gb() -> Optional[float]:
    """Memory free for new work, in GB: on macOS the kernel's own free share (what
    ``memory_pressure`` prints and jetsam acts on), on Linux MemAvailable."""
    if sys.platform == "darwin":
        level, total = _sysctl("kern.memorystatus_level"), _sysctl("hw.memsize")
        return None if level is None or not total else level / 100 * total / GB
    try:
        with open("/proc/meminfo") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return int(line.split()[1]) * 1024 / GB
    except OSError:
        pass
    return None


# ---------------------------------------------------------------- telling

def label() -> str:
    """This job in a few words, for the log."""
    argv = [Path(sys.argv[0]).name if sys.argv and sys.argv[0] else "python"] + sys.argv[1:]
    return " ".join(a for a in argv[:5] if a)[:120]


def _say(message: str, notify: bool = False) -> None:
    line = f"memguard: {message}"
    print(line, file=sys.stderr, flush=True)
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        if LOG.exists() and LOG.stat().st_size > 1_000_000:
            LOG.replace(LOG.with_suffix(".log.1"))
        with open(LOG, "a") as f:
            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} [{os.getpid()}] {message}\n")
    except OSError:
        pass
    if notify and sys.platform == "darwin":
        text = message.replace("\\", "/").replace('"', "'")
        try:
            subprocess.Popen(["osascript", "-e",
                              f'display notification "{text}" with title "RoadDraft memory guard"'],
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except OSError:
            pass


# ---------------------------------------------------------------- before a job

def wait_for_memory(need: Optional[float] = None, what: str = "", free: Callable = free_gb,
                    sleep: Callable = time.sleep, every: float = 10.0) -> float:
    """Wait until ``need`` GB (``START_GB``) is free; the seconds waited."""
    if not enabled():
        return 0.0
    need = START_GB if need is None else need
    what = what or label()
    waited, told = 0.0, None
    while True:
        room = free()
        if room is None or room >= need:
            if waited:
                _say(f"{what}: {room or 0:.1f} GB free, starting after {waited / 60:.1f} min")
            return waited
        if told is None or waited - told >= 300:
            _say(f"{what}: waiting for {need:g} GB of free memory ({room:.1f} GB now)")
            told = waited
        sleep(every)
        waited += every


def fit_workers(asked: int, per_worker: Optional[float] = None, free: Callable = free_gb) -> int:
    """``asked`` workers, or fewer (never under one) if they would not fit in free memory
    with ``RESERVE_GB`` kept back."""
    asked = max(1, int(asked))
    if asked == 1 or not enabled():
        return asked
    room = free()
    if room is None:
        return asked
    per = WORKER_GB if per_worker is None else per_worker
    fits = max(1, int((room - RESERVE_GB) // per))
    if fits < asked:
        _say(f"{label()}: {asked} workers asked, {fits} fit in {room:.1f} GB free "
             f"({per:g} GB a worker, {RESERVE_GB:g} GB kept back)")
    return min(asked, fits)


def hold_lock(name: str, what: str = ""):
    """Hold the machine-wide lock ``name`` for the rest of this process, waiting while another
    process holds it; the open file (keep it), or None when the guard is off.  The kernel lets
    go of it when the process ends, however it ends."""
    if not enabled():
        return None
    import fcntl
    LOCKS.mkdir(parents=True, exist_ok=True)
    f = open(LOCKS / f"{name}.lock", "a+")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        f.seek(0)
        holder = f.read().strip() or "another process"
        _say(f"{what or label()}: waiting for {name}, held by {holder}")
        started = time.time()
        fcntl.flock(f, fcntl.LOCK_EX)
        _say(f"{what or label()}: got {name} after {(time.time() - started) / 60:.1f} min")
    f.seek(0)
    f.truncate()
    f.write(f"pid {os.getpid()} ({what or label()}) since {time.strftime('%H:%M:%S')}\n")
    f.flush()
    return f


# ---------------------------------------------------------------- while a job runs

def _table() -> Dict[int, Tuple[int, str]]:
    """Every process: pid -> (parent pid, command line)."""
    out = subprocess.run(["ps", "-Ao", "pid=,ppid=,command="], capture_output=True,
                         text=True).stdout
    rows = {}
    for line in out.splitlines():
        parts = line.split(None, 2)
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            rows[int(parts[0])] = (int(parts[1]), parts[2] if len(parts) > 2 else "")
    return rows


def _tree(root: int, rows: Dict[int, Tuple[int, str]]) -> List[int]:
    """``root`` and every process under it."""
    children: Dict[int, List[int]] = {}
    for pid, (ppid, _cmd) in rows.items():
        children.setdefault(ppid, []).append(pid)
    tree, todo = [], [root]
    while todo:
        pid = todo.pop()
        if pid in rows and pid not in tree:
            tree.append(pid)
            todo.extend(children.get(pid, []))
    return tree


def _signal(pids, sig) -> None:
    for pid in pids:
        try:
            os.kill(pid, sig)
        except (ProcessLookupError, PermissionError):
            pass


def watch(pid: int, what: str = "", free: Callable = free_gb, every: float = EVERY,
          table: Callable = _table, clock: Callable = time.monotonic,
          sleep: Callable = time.sleep) -> str:
    """Guard the job ``pid`` and everything under it until it ends (see the module text);
    ``"ended"`` or ``"killed"``."""
    me = os.getpid()
    what = what or f"pid {pid}"
    seen: Dict[int, str] = {}  # every process of the job seen, with its command line
    paused_since: Optional[float] = None
    while True:
        rows = table()
        if pid not in rows:
            # the job is over: end what it left behind (now under launchd) -- only processes
            # seen in the job, by the same command line, so a reused pid is left alone
            left = [p for p, cmd in seen.items()
                    if p != me and p in rows and rows[p][0] == 1 and rows[p][1] == cmd]
            if left:
                _signal(left, signal.SIGTERM)
                _signal(left, signal.SIGCONT)
                _say(f"{what} ended; ended {len(left)} process(es) it left running")
            return "ended"
        tree = [p for p in _tree(pid, rows) if p != me]
        for p in tree:
            seen[p] = rows[p][1]
        room = free()
        if room is not None:
            if paused_since is None and room < PAUSE_GB:
                _signal(tree, signal.SIGSTOP)
                paused_since = clock()
                _say(f"{what}: only {room:.1f} GB free, paused {len(tree)} process(es) until "
                     f"{RESUME_GB:g} GB is free", notify=True)
            elif paused_since is not None and room >= RESUME_GB:
                _signal(tree, signal.SIGCONT)
                _say(f"{what}: {room:.1f} GB free, going on after "
                     f"{(clock() - paused_since) / 60:.1f} min paused")
                paused_since = None
            elif (paused_since is not None and room < KILL_GB
                  and clock() - paused_since >= KILL_AFTER):
                _signal(tree, signal.SIGTERM)
                _signal(tree, signal.SIGCONT)  # a stopped process acts on SIGTERM once it runs
                _say(f"{what}: still only {room:.1f} GB free after {KILL_AFTER:g} s paused, "
                     f"ended it so the Mac does not run out of memory; run it again later",
                     notify=True)
                sleep(5.0)
                rows = table()
                _signal([p for p in tree if p in rows and rows[p][1] == seen.get(p)],
                        signal.SIGKILL)
                return "killed"
        sleep(every)


def guard(what: str = "") -> Optional[subprocess.Popen]:
    """Start the watcher for this process -- once per job: a process already under a guard
    (a pool worker, a test's subprocess) shares it."""
    global _WATCHER
    if not enabled() or os.environ.get(GUARDED):
        return None
    os.environ[GUARDED] = str(os.getpid())
    _WATCHER = _start_watcher(os.getpid(), what or label())
    return _WATCHER


def _start_watcher(pid: int, what: str) -> Optional[subprocess.Popen]:
    src = str(Path(__file__).resolve().parents[1])
    env = {**os.environ, GUARDED: str(pid),
           "PYTHONPATH": os.pathsep.join(p for p in (src, os.environ.get("PYTHONPATH")) if p)}
    try:
        # a session of its own, so a ^C to the job's terminal leaves it to clean up after
        return subprocess.Popen([sys.executable, "-m", "roaddraft.memguard", "watch", str(pid),
                                 what], env=env, stdin=subprocess.DEVNULL,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except OSError as exc:
        _say(f"{what}: could not start the watcher ({exc}); running unguarded")
        return None


def run(cmd: List[str]) -> int:
    """Run ``cmd`` once memory allows, under a watcher; its exit code."""
    what = " ".join(cmd)[:120]
    wait_for_memory(what=what)
    env = dict(os.environ)
    if enabled():
        env[GUARDED] = "run"
    proc = subprocess.Popen(cmd, env=env)
    if enabled() and not os.environ.get(GUARDED):
        _start_watcher(proc.pid, what)
    try:
        return proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        return proc.wait()


def main(argv: Optional[List[str]] = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv[:1] == ["watch"] and len(argv) >= 2:
        signal.signal(signal.SIGINT, signal.SIG_IGN)
        watch(int(argv[1]), " ".join(argv[2:]))
        return 0
    if argv[:1] == ["run"]:
        cmd = argv[2:] if argv[1:2] == ["--"] else argv[1:]
        if not cmd:
            print("usage: python -m roaddraft.memguard run -- CMD ...", file=sys.stderr)
            return 2
        return run(cmd)
    if argv[:1] in (["status"], []):
        room = free_gb()
        print(f"free: {'unknown' if room is None else f'{room:.1f} GB'}; guard "
              f"{'on' if enabled() else 'OFF'}; start at {START_GB:g} GB, pause below "
              f"{PAUSE_GB:g}, resume at {RESUME_GB:g}, end below {KILL_GB:g} after "
              f"{KILL_AFTER:g} s paused; pool workers {WORKER_GB:g} GB each with "
              f"{RESERVE_GB:g} GB kept back; log {LOG}")
        return 0
    print("\n".join(__doc__.strip().splitlines()[-2:]), file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
