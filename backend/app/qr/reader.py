"""Reads QR codes from untrusted images in a separate, confined process (see child.py).

The texts are returned as found. They are hostile input: never resolve or open them.
"""

import contextlib
import json
import os
import struct
import subprocess  # nosec B404 - only starts our own child program
import sys
import threading
import time
from collections.abc import Sequence
from importlib.util import find_spec
from pathlib import Path
from typing import IO, NamedTuple

from app.qr.child import MAX_CODES, MAX_IMAGE_BYTES, MAX_MEMORY_BYTES, MAX_TEXT_CHARS

MAX_IMAGES = 20
# JSON writes one character as at most 12 bytes.
_MAX_LINE_BYTES = MAX_CODES * (MAX_TEXT_CHARS * 12 + 4) + 100
_CHILD = Path(__file__).with_name("child.py")
_CLEANUP_SECONDS = 2.0


class QrReport(NamedTuple):
    """`not_read` counts the images that were not, or not completely, checked.

    An image can have texts and still be counted, for example a very long animation.
    """

    texts: tuple[tuple[str, ...], ...]
    not_read: int
    left_out: int = 0  # Part of `not_read`: beyond the limit, so never tried.


type _Results = dict[int, tuple[tuple[str, ...], bool]]


def read_qr_codes(images: Sequence[bytes], timeout: float = 8.0) -> QrReport:
    """Texts per image, without repeats. A failure means "not checked", never an exception."""
    # The same picture often comes back, for example a logo in every reply. Once is enough.
    first = {data: i for i, data in reversed(list(enumerate(images)))}
    usable = [i for i, d in enumerate(images) if 0 < len(d) <= MAX_IMAGE_BYTES and first[d] == i]
    chosen = usable[:MAX_IMAGES]
    results: _Results = {}
    if chosen:
        try:
            results = _run_child([images[i] for i in chosen], time.monotonic() + timeout)
        except OSError, RuntimeError:  # The process or a thread could not start.
            results = {}
    by_image = {chosen[position]: result for position, result in results.items()}
    return QrReport(
        texts=tuple(by_image[i][0] if i in by_image else () for i in range(len(images))),
        not_read=sum(first[d] not in by_image or not by_image[first[d]][1] for d in images),
        left_out=len(usable) - len(chosen),
    )


def _run_child(images: list[bytes], deadline: float) -> _Results:
    results: _Results = {}
    process = subprocess.Popen(  # noqa: S603  # nosec B603 - fixed program, no shell
        _command(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        env=_environment(),
        creationflags=_CREATION_FLAGS,
    )
    threads: list[threading.Thread] = []
    job: int | None = None
    try:
        job = _confine(process)
        if process.stdin is None or process.stdout is None:
            return results
        # Pipes have no portable timeout, so threads do the blocking work.
        threads = [
            threading.Thread(target=_send, args=(process.stdin, images), daemon=True),
            threading.Thread(
                target=_receive, args=(process.stdout, len(images), results), daemon=True
            ),
        ]
        for thread in threads:
            thread.start()
        threads[1].join(max(0.0, deadline - time.monotonic()))
    finally:
        process.kill()
        _close_job(job)
        with contextlib.suppress(subprocess.TimeoutExpired):
            process.wait(_CLEANUP_SECONDS)
        for thread in threads:
            thread.join(_CLEANUP_SECONDS)
        for pipe in (process.stdin, process.stdout):
            if pipe is not None:
                with contextlib.suppress(OSError):
                    pipe.close()
    return dict(results)


def _command() -> list[str]:
    libraries = []
    for name in ("PIL", "zxingcpp"):
        spec = find_spec(name)
        if spec is None or spec.origin is None:
            raise FileNotFoundError(name)
        libraries.append(str(Path(spec.origin).parent.parent))
    # On Windows a virtual environment's python.exe starts the real one as a second process, which
    # the one-process limit forbids. So start the real one.
    python = str(getattr(sys, "_base_executable", None) or sys.executable)
    return [python, "-I", "-S", "-B", str(_CHILD), *dict.fromkeys(libraries)]


def _environment() -> dict[str, str]:
    # Windows needs SYSTEMROOT to start Python. The rest may hold secrets.
    return {name: os.environ[name] for name in ("SYSTEMROOT",) if name in os.environ}


def _send(pipe: IO[bytes], images: list[bytes]) -> None:
    try:
        for data in images:
            pipe.write(struct.pack("<I", len(data)))
            pipe.write(data)
            pipe.flush()
    except OSError:
        pass  # The child ended early. The missing results show it.


def _receive(pipe: IO[bytes], count: int, results: _Results) -> None:
    """Collect results until the child ends or says something unexpected."""
    for position in range(count):
        try:
            result = _parse(pipe.readline(_MAX_LINE_BYTES), position)
        except OSError, ValueError, RecursionError:
            return
        if result is None:
            return
        results[position] = result


def _parse(line: bytes, position: int) -> tuple[tuple[str, ...], bool] | None:
    """Check one line from the child, which hostile image data may control."""
    if not line.endswith(b"\n"):
        return None
    match json.loads(line):
        case [int(index), bool(complete), list(texts)] if (
            index == position
            and not isinstance(index, bool)
            and len(texts) <= MAX_CODES
            and all(isinstance(t, str) and len(t) <= MAX_TEXT_CHARS for t in texts)
        ):
            for text in texts:
                text.encode()  # Refuses lone surrogates, which break later storage.
            return tuple(texts), complete
    return None


if sys.platform == "win32":
    import ctypes
    from ctypes import wintypes

    class _BasicLimits(ctypes.Structure):
        _fields_ = (
            ("PerProcessUserTimeLimit", ctypes.c_int64),
            ("PerJobUserTimeLimit", ctypes.c_int64),
            ("LimitFlags", wintypes.DWORD),
            ("MinimumWorkingSetSize", ctypes.c_size_t),
            ("MaximumWorkingSetSize", ctypes.c_size_t),
            ("ActiveProcessLimit", wintypes.DWORD),
            ("Affinity", ctypes.c_size_t),
            ("PriorityClass", wintypes.DWORD),
            ("SchedulingClass", wintypes.DWORD),
        )

    class _ExtendedLimits(ctypes.Structure):
        _fields_ = (
            ("Basic", _BasicLimits),
            ("IoInfo", ctypes.c_uint64 * 6),
            ("ProcessMemoryLimit", ctypes.c_size_t),
            ("JobMemoryLimit", ctypes.c_size_t),
            ("PeakProcessMemoryUsed", ctypes.c_size_t),
            ("PeakJobMemoryUsed", ctypes.c_size_t),
        )

    _CREATION_FLAGS = subprocess.DETACHED_PROCESS  # No console window or helper process.
    _ACTIVE_PROCESS = 0x8
    _PROCESS_MEMORY = 0x100
    _DIE_ON_UNHANDLED_EXCEPTION = 0x400
    _KILL_ON_JOB_CLOSE = 0x2000
    _EXTENDED_LIMIT_INFORMATION = 9

    _kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    _kernel32.CreateJobObjectW.argtypes = (ctypes.c_void_p, wintypes.LPCWSTR)
    _kernel32.CreateJobObjectW.restype = wintypes.HANDLE
    _kernel32.SetInformationJobObject.argtypes = (
        wintypes.HANDLE,
        ctypes.c_int,
        ctypes.c_void_p,
        wintypes.DWORD,
    )
    _kernel32.AssignProcessToJobObject.argtypes = (wintypes.HANDLE, wintypes.HANDLE)
    _kernel32.CloseHandle.argtypes = (wintypes.HANDLE,)

    def _confine(process: subprocess.Popen[bytes]) -> int | None:
        """Put the child in a job. Windows closes the job, and kills the child, if we die."""
        job: int | None = _kernel32.CreateJobObjectW(None, None)
        if not job:
            raise ctypes.WinError(ctypes.get_last_error())
        limits = _ExtendedLimits()
        limits.Basic.LimitFlags = (
            _ACTIVE_PROCESS | _PROCESS_MEMORY | _DIE_ON_UNHANDLED_EXCEPTION | _KILL_ON_JOB_CLOSE
        )
        limits.Basic.ActiveProcessLimit = 1
        limits.ProcessMemoryLimit = MAX_MEMORY_BYTES
        handle = int(process._handle)  # type: ignore[attr-defined]  # missing from the stubs
        if not (
            _kernel32.SetInformationJobObject(
                job, _EXTENDED_LIMIT_INFORMATION, ctypes.byref(limits), ctypes.sizeof(limits)
            )
            and _kernel32.AssignProcessToJobObject(job, handle)
        ):
            error = ctypes.WinError(ctypes.get_last_error())
            _close_job(job)
            raise error
        return job

    def _close_job(job: int | None) -> None:
        if job is not None:
            _kernel32.CloseHandle(job)

else:
    _CREATION_FLAGS = 0

    def _confine(process: subprocess.Popen[bytes]) -> int | None:
        """Nothing to do: on Linux the child limits itself before it reads any input."""
        return None

    def _close_job(job: int | None) -> None:
        pass
