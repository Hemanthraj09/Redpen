"""Run symbolic checks behind a wall-clock deadline, including on Windows.

One warm worker process does the maths. Spawning a fresh process (and importing SymPy) for
every check used up most of the 3 s budget under load, so checks timed out for no maths reason.
"""

from collections.abc import Callable
from multiprocessing import get_context
from multiprocessing.connection import Connection
from threading import Lock
from typing import Any, TypeVar

T = TypeVar("T")
STARTUP_SECONDS = 60.0  # Generous: first import of SymPy on a cold laptop is slow, and is not maths.


def _serve(pipe: Connection) -> None:
    # Pay the heavy imports once per worker, before the first deadline starts.
    import sympy.calculus.util  # noqa: F401
    import sympy.parsing.sympy_parser  # noqa: F401

    pipe.send("ready")
    while True:
        check, args = pipe.recv()
        try:
            pipe.send(check(*args))
        except Exception:
            # Solver and parsing failures cannot establish that a student made a mistake.
            pipe.send(None)


class _Worker:
    def __init__(self) -> None:
        context = get_context("spawn")
        self.pipe, child_end = context.Pipe()
        self.process = context.Process(target=_serve, args=(child_end,), daemon=True)
        self.process.start()
        child_end.close()
        if not self.pipe.poll(STARTUP_SECONDS) or self.pipe.recv() != "ready":
            self.stop()
            raise RuntimeError("Symbolic worker did not start")

    def stop(self) -> None:
        # A thread timeout would leave its SymPy computation running, so the process is killed.
        if self.process.is_alive():
            self.process.kill()
        self.process.join()
        self.pipe.close()


_worker: _Worker | None = None
_lock = Lock()  # One check at a time: the worker has a single request/response pipe.


def bounded(check: Callable[..., T], *args: Any, seconds: float = 3.0) -> T | None:
    global _worker
    with _lock:
        try:
            if _worker is None:
                _worker = _Worker()
            _worker.pipe.send((check, args))
            if _worker.pipe.poll(seconds):
                return _worker.pipe.recv()
        except (OSError, EOFError, RuntimeError):
            pass
        # Timeout or a broken pipe: discard the worker so the next check starts clean.
        if _worker is not None:
            _worker.stop()
            _worker = None
        return None
