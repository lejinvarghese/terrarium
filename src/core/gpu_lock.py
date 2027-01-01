"""Cross-process, first-come-first-served lock for the one local GPU.

Only one Ollama generation should run at a time. Callers take the lock per model
call, not per job, so a long background job (a cafe evening, a daily exploration)
yields between calls and an interactive chat waits at most one generation.

Ordering is a ticket queue. The lock file at ``path`` holds a ticket counter and
is flocked only for the few instructions that issue a ticket or scan the queue.
Every ticket is a file in ``<path>.q/`` that its owner keeps flocked from the
moment it is issued until its turn ends. A caller waits by flocking each older
ticket in order, so turns are granted strictly in ticket order. The kernel
drops a flock when its process dies, so a ticket whose file can be flocked is
stale and never blocks anyone.
"""

import fcntl
import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

LOCK_PATH = Path(os.getenv("TERRARIUM_GPU_LOCK", Path(__file__).parents[2] / "data" / ".gpu.lock"))

_TICKET_DIGITS = 20
_POLL_SECONDS = 0.02


def _queue_dir(path: Path) -> Path:
    return path.with_name(path.name + ".q")


def _ticket_path(queue: Path, ticket: int) -> Path:
    return queue / f"{ticket:0{_TICKET_DIGITS}d}"


def _tickets(queue: Path) -> list[int]:
    """Ticket numbers present in the queue directory, oldest first."""
    found = []
    with os.scandir(queue) as entries:
        for entry in entries:
            if len(entry.name) == _TICKET_DIGITS and entry.name.isdigit():
                found.append(int(entry.name))
    return sorted(found)


@contextmanager
def _meta_lock(path: Path) -> Iterator[int]:
    """Exclusive short-lived lock on the counter file; yields its descriptor."""
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o644)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield fd
    finally:
        os.close(fd)


def _try_flock(fd: int) -> bool:
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return False
    return True


def _unlink(path: Path) -> None:
    try:
        path.unlink()
    except FileNotFoundError:
        pass


def _issue_ticket(path: Path, queue: Path) -> tuple[int, int, list[int]]:
    """Issue a locked ticket; returns (number, open descriptor, older live-or-stale tickets)."""
    with _meta_lock(path) as meta:
        queue.mkdir(parents=True, exist_ok=True)
        older = _tickets(queue)
        raw = os.pread(meta, 32, 0).strip()
        ticket = max(int(raw) if raw else 0, older[-1] + 1 if older else 0)
        os.ftruncate(meta, 0)
        os.pwrite(meta, str(ticket + 1).encode(), 0)
        fd = os.open(_ticket_path(queue, ticket), os.O_RDWR | os.O_CREAT | os.O_EXCL, 0o644)
        fcntl.flock(fd, fcntl.LOCK_EX)
    return ticket, fd, older


def _wait_for(ticket_file: Path, deadline: float | None) -> None:
    """Return once the owner of ``ticket_file`` is done or dead."""
    try:
        fd = os.open(ticket_file, os.O_RDWR)
    except FileNotFoundError:
        return
    try:
        if deadline is None:
            fcntl.flock(fd, fcntl.LOCK_EX)
        else:
            while not _try_flock(fd):
                if time.monotonic() >= deadline:
                    raise TimeoutError("timed out waiting for the GPU")
                time.sleep(_POLL_SECONDS)
    finally:
        os.close(fd)
    _unlink(ticket_file)


@contextmanager
def gpu_lock(path: Path = LOCK_PATH, timeout: float | None = None):
    """Hold the GPU for the duration of the with-block.

    Callers are served strictly in arrival order across processes. Blocks until
    the GPU is free, or raises TimeoutError after ``timeout`` seconds of waiting.
    A process that dies while holding or waiting for a turn never blocks others.
    The turn ends when the block exits, even in forked children that inherited it.
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    queue = _queue_dir(path)
    deadline = None if timeout is None else time.monotonic() + timeout
    ticket, fd, older = _issue_ticket(path, queue)
    ticket_file = _ticket_path(queue, ticket)
    try:
        for number in older:
            _wait_for(_ticket_path(queue, number), deadline)
        yield
    finally:
        _unlink(ticket_file)
        fcntl.flock(fd, fcntl.LOCK_UN)
        os.close(fd)


def gpu_waiters(path: Path = LOCK_PATH) -> int:
    """Number of callers queued behind the current holder (0 when idle)."""
    path = Path(path)
    queue = _queue_dir(path)
    if not queue.is_dir():
        return 0
    live = 0
    with _meta_lock(path):
        for number in _tickets(queue):
            ticket_file = _ticket_path(queue, number)
            try:
                fd = os.open(ticket_file, os.O_RDWR)
            except FileNotFoundError:
                continue
            try:
                if _try_flock(fd):
                    _unlink(ticket_file)
                else:
                    live += 1
            finally:
                os.close(fd)
    return max(live - 1, 0)
