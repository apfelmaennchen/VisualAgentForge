"""Which process owns a running job or flow run.

Jobs and flow runs store the id of the process that drives them (`pid`).
After a crash or restart their rows still say "running"; they are only
cleaned up when that process is gone, so the server never marks the runs
of a `vaf` CLI process (e.g. from cron) as cancelled while they go on.
"""

from __future__ import annotations

import os
import sys


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
    if sys.platform == "win32":
        return _windows_pid_alive(pid)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # exists, owned by another user
    except OSError:
        return False
    return True


def owned_elsewhere(pid: int | None) -> bool:
    """Driven by another process that still runs (not by this one)."""
    return bool(pid) and pid != os.getpid() and pid_alive(pid)


# Defined on Windows only: ctypes has WinDLL only there, and the type checker
# then checks this part only for Windows (mypy --platform win32)
if sys.platform == "win32":
    def _windows_pid_alive(pid: int) -> bool:
        """os.kill(pid, 0) must not be used on Windows: signal 0 is CTRL_C_EVENT
        there, it would send Ctrl+C to the process group instead of checking it."""
        import ctypes

        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # access denied: it exists (another user's)
        try:
            code = ctypes.c_ulong()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
