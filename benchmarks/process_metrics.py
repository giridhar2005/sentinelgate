"""Read process ownership counters without starting external profilers."""

from __future__ import annotations

import ctypes
import os
import platform
from pathlib import Path


class DarwinTaskInfo(ctypes.Structure):
    # proc_taskinfo from the Darwin SDK's <sys/proc_info.h>.
    _fields_ = [
        ("virtual_size", ctypes.c_uint64),
        ("resident_size", ctypes.c_uint64),
        ("cpu_and_thread_times", ctypes.c_uint64 * 4),
        ("policy_and_activity_counters", ctypes.c_int32 * 9),
        ("thread_count", ctypes.c_int32),
        ("running_and_priority", ctypes.c_int32 * 2),
    ]


def task_memory_and_threads(pid: int) -> tuple[int, int]:
    """Read current RSS in bytes and native thread count for a local process."""
    if platform.system() == "Darwin":
        libproc = ctypes.CDLL("/usr/lib/libproc.dylib", use_errno=True)
        info = DarwinTaskInfo()
        result = libproc.proc_pidinfo(
            pid, 4, ctypes.c_uint64(0), ctypes.byref(info), ctypes.sizeof(info)
        )
        if result != ctypes.sizeof(info):
            raise OSError(ctypes.get_errno(), f"PROC_PIDTASKINFO failed for process {pid}")
        return int(info.resident_size), int(info.thread_count)
    status = dict(
        line.split(":", 1) for line in Path(f"/proc/{pid}/status").read_text().splitlines()
    )
    return int(status["VmRSS"].split()[0]) * 1024, int(status["Threads"])


def current_rss_bytes() -> int:
    return task_memory_and_threads(os.getpid())[0]
