"""Tests for the first-come-first-served cross-process GPU lock."""

import multiprocessing as mp
import os
import signal
import time
from pathlib import Path

import pytest

from src.core.gpu_lock import gpu_lock, gpu_waiters

CTX = mp.get_context("fork")


def _wait_until(predicate, timeout: float = 10.0) -> None:
    end = time.monotonic() + timeout
    while not predicate():
        assert time.monotonic() < end, "condition not reached"
        time.sleep(0.01)


def _worker(path, name, log, entered, hold):
    entered.set()
    with gpu_lock(path):
        with open(log, "a") as fh:
            fh.write(name + "\n")
        time.sleep(hold)


def _holder_forever(path, ready):
    with gpu_lock(path):
        ready.set()
        time.sleep(60)


def _waiter_forever(path, ready):
    ready.set()
    with gpu_lock(path):
        time.sleep(60)


@pytest.fixture
def lock_path(tmp_path: Path) -> Path:
    return tmp_path / "gpu.lock"


def test_strict_arrival_order(lock_path, tmp_path):
    log = tmp_path / "order.log"
    names = [f"w{i}" for i in range(6)]
    procs = []
    with gpu_lock(lock_path):
        for i, name in enumerate(names):
            entered = CTX.Event()
            proc = CTX.Process(target=_worker, args=(lock_path, name, log, entered, 0.02))
            proc.start()
            procs.append(proc)
            entered.wait(5)
            _wait_until(lambda n=i + 1: gpu_waiters(lock_path) == n)
    for proc in procs:
        proc.join(20)
        assert proc.exitcode == 0
    assert log.read_text().split() == names


def test_killed_holder_does_not_block(lock_path):
    ready = CTX.Event()
    holder = CTX.Process(target=_holder_forever, args=(lock_path, ready))
    holder.start()
    assert ready.wait(5)
    os.kill(holder.pid, signal.SIGKILL)
    holder.join(5)
    with gpu_lock(lock_path, timeout=5):
        pass
    assert gpu_waiters(lock_path) == 0


def test_killed_waiter_does_not_block(lock_path):
    with gpu_lock(lock_path):
        ready = CTX.Event()
        waiter = CTX.Process(target=_waiter_forever, args=(lock_path, ready))
        waiter.start()
        assert ready.wait(5)
        _wait_until(lambda: gpu_waiters(lock_path) == 1)
        os.kill(waiter.pid, signal.SIGKILL)
        waiter.join(5)
        assert gpu_waiters(lock_path) == 0
    with gpu_lock(lock_path, timeout=5):
        pass


def test_timeout_raises_and_leaves_queue_clean(lock_path):
    with gpu_lock(lock_path):
        start = time.monotonic()
        with pytest.raises(TimeoutError):
            with gpu_lock(lock_path, timeout=0.2):
                pytest.fail("should not acquire")
        assert time.monotonic() - start >= 0.2
        assert gpu_waiters(lock_path) == 0
    with gpu_lock(lock_path, timeout=1):
        pass


def test_gpu_waiters_counts(lock_path):
    assert gpu_waiters(lock_path) == 0
    with gpu_lock(lock_path):
        assert gpu_waiters(lock_path) == 0
        procs = []
        for expected in (1, 2, 3):
            ready = CTX.Event()
            proc = CTX.Process(target=_worker, args=(lock_path, "x", os.devnull, ready, 0))
            proc.start()
            procs.append(proc)
            ready.wait(5)
            _wait_until(lambda n=expected: gpu_waiters(lock_path) == n)
    for proc in procs:
        proc.join(20)
    assert gpu_waiters(lock_path) == 0


def test_two_paths_are_independent(tmp_path):
    a, b = tmp_path / "a.lock", tmp_path / "b.lock"
    with gpu_lock(a):
        with gpu_lock(b, timeout=1):
            assert gpu_waiters(a) == 0
            assert gpu_waiters(b) == 0
        with pytest.raises(TimeoutError):
            with gpu_lock(a, timeout=0.1):
                pass
