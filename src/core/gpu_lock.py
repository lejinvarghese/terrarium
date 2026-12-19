"""Cross-process lock for the one local GPU.

Only one Ollama generation should run at a time. Callers take the lock per model
call, not per job, so a long background job (a cafe evening, a daily exploration)
yields between calls and an interactive chat waits at most one generation.
"""

import fcntl
import os
from contextlib import contextmanager
from pathlib import Path

LOCK_PATH = Path(os.getenv("TERRARIUM_GPU_LOCK", Path(__file__).parents[2] / "data" / ".gpu.lock"))


@contextmanager
def gpu_lock(path: Path = LOCK_PATH):
    """Hold the GPU for the duration of the with-block (blocks until free)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(fh, fcntl.LOCK_UN)
