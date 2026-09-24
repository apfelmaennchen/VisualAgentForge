"""Which process owns a running job or flow run.

Jobs and flow runs store the id of the process that drives them (`pid`).
After a crash or restart their rows still say "running"; they are only
cleaned up when that process is gone, so the server never marks the runs
of a `vaf` CLI process (e.g. from cron) as cancelled while they go on.
"""

from __future__ import annotations

import os


def pid_alive(pid: int | None) -> bool:
    if not pid:
        return False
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
