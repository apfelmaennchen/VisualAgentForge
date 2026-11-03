"""
Visual Agent Forge - Script Runner
==================================
Runs the script steps of flows, each in a subprocess of its own:

1. an inline Python function (a ```python block of the flow file),
2. a function in scripts/<name>.py (or its `main`),
3. a command: a file in scripts/ or a program on the PATH.

`execution_mode` narrows that: "python" only 1 and 2, "cli" only 3.

A subprocess is not a sandbox: scripts run with the user's rights, like
anything else the flow's author puts into the project. The subprocess keeps
a broken or hanging script away from the server (timeout, crash, memory),
and its environment holds only a few system variables plus the project's
.env, not the rest of VAF's environment (e.g. VAF_API_KEY).

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.config import settings

DEFAULT_TIMEOUT = 120.0  # seconds
# Taken from VAF's environment; everything else a script needs comes from the project's .env
SYSTEM_ENV_KEYS = ("PATH", "HOME", "LANG", "LC_ALL", "USER", "TMPDIR", "PYTHONPATH", "SYSTEMROOT")
MAX_OUTPUT_LINES_IN_ERROR = 20
_POSIX = os.name == "posix"

# Runs one Python function and writes its result as JSON to stdout. print()
# in the script goes to stderr, so it cannot corrupt the result.
_PYTHON_RUNNER = r'''
import asyncio, inspect, json, sys, traceback

CODE_NAME = "<flow code>"


def call(payload):
    name, inputs = payload["function_name"], payload.get("inputs", {})
    if "file_path" in payload:
        import importlib.util
        spec = importlib.util.spec_from_file_location("flow_script", payload["file_path"])
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        fn = getattr(module, name, None) or getattr(module, "main", None)
        if not callable(fn):
            raise LookupError(f"Neither '{name}' nor 'main' is defined in {payload['file_path']}.")
        # A scripts/ file may take a subset of the inputs
        params = inspect.signature(fn).parameters
        if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
            inputs = {k: v for k, v in inputs.items() if k in params}
    else:
        namespace = {"__name__": "flow_script"}
        exec(compile(payload["code"], CODE_NAME, "exec"), namespace)
        fn = namespace.get(name)
        if not callable(fn):
            raise LookupError(f"The code block defines no function '{name}'.")
    result = fn(**inputs)
    return asyncio.run(result) if inspect.iscoroutine(result) else result


def where(exc, payload):
    """The script's own line where the error happened, not the runner's."""
    own = (CODE_NAME, payload.get("file_path"))
    frames = [f for f in traceback.extract_tb(exc.__traceback__) if f.filename in own]
    if not frames:
        return ""
    frame = frames[-1]
    place = "the code block" if frame.filename == CODE_NAME else frame.filename.rsplit("/", 1)[-1]
    return f" (in {frame.name}, line {frame.lineno} of {place})"


if __name__ == "__main__":
    result_out, sys.stdout = sys.stdout, sys.stderr
    payload = json.loads(sys.stdin.read() or "{}")
    try:
        result = call(payload)
        text = json.dumps(result, default=str, ensure_ascii=False)
    except Exception as exc:
        result_out.write(json.dumps({"error": f"{type(exc).__name__}: {exc}{where(exc, payload)}"}))
        sys.exit(1)
    # UTF-8 bytes whatever the console's code page (Windows: cp1252, no emoji)
    result_out.buffer.write(text.encode("utf-8"))
'''


class ScriptExecutionException(Exception):
    """A script step failed: its error, exit status or timeout."""

    def __init__(self, script_name: str, return_code: int, stderr: str):
        self.script_name = script_name
        self.return_code = return_code
        self.stderr = stderr
        super().__init__(f"Script '{script_name}' failed (exit status {return_code}): {stderr.strip()}")


async def run_script(
    script_name: str,
    project_dir: Path,
    inputs: dict[str, Any],
    execution_mode: str = "auto",
    inline_scripts: dict[str, str] | None = None,
    timeout: float | None = None,
    project_env: dict[str, str] | None = None,
) -> Any:
    """The script's result: a Python function's return value, a command's
    output (parsed as JSON if it is JSON)."""
    if not script_name:
        raise ValueError("A script step needs a 'script'.")
    timeout = timeout or DEFAULT_TIMEOUT
    env = _environment(project_env or {})
    inline_scripts = inline_scripts or {}
    logger.info(f"Running script '{script_name}' ({execution_mode}).")

    if execution_mode != "cli" and script_name in inline_scripts:
        payload = {"function_name": script_name, "code": inline_scripts[script_name], "inputs": inputs}
        return await _run_python(script_name, payload, project_dir, env, timeout)

    scripts_dir = (project_dir / settings.SCRIPTS_DIRNAME).resolve()
    candidate = (scripts_dir / script_name).resolve()
    if not candidate.is_relative_to(scripts_dir):
        raise ValueError(f"Script '{script_name}' is outside the project's {settings.SCRIPTS_DIRNAME}/ folder.")
    if not candidate.suffix and candidate.with_suffix(".py").is_file():
        candidate = candidate.with_suffix(".py")

    if execution_mode != "cli" and candidate.is_file() and candidate.suffix == ".py":
        payload = {"function_name": candidate.stem, "file_path": str(candidate), "inputs": inputs}
        return await _run_python(script_name, payload, project_dir, env, timeout)
    if execution_mode == "python":
        raise FileNotFoundError(
            f"Script '{script_name}' is neither a function in the flow's Python blocks nor "
            f"{settings.SCRIPTS_DIRNAME}/{script_name}.py."
        )
    return await _run_command(script_name, candidate, project_dir, inputs, env, timeout)


async def _run_python(
    script_name: str, payload: dict[str, Any], project_dir: Path, env: dict[str, str], timeout: float
) -> Any:
    stdout, stderr, code = await _run(
        [sys.executable, "-c", _PYTHON_RUNNER], script_name, project_dir, env, timeout,
        stdin=json.dumps(payload, default=str).encode("utf-8"),
    )
    try:
        parsed = json.loads(stdout) if stdout else None
    except json.JSONDecodeError:
        parsed = None
    if code != 0:
        error = parsed.get("error") if isinstance(parsed, dict) else None
        raise ScriptExecutionException(script_name, code, _with_output(error or "", stderr))
    return parsed


async def _run_command(
    script_name: str,
    candidate: Path,
    project_dir: Path,
    inputs: dict[str, Any],
    env: dict[str, str],
    timeout: float,
) -> Any:
    """A file in scripts/ or a program on the PATH, e.g. `pandoc --version`.
    Arguments come from the command itself and the input `args`; the other
    inputs become environment variables (`topic` -> TOPIC)."""
    if candidate.is_file():
        command = [sys.executable, str(candidate)] if candidate.suffix == ".py" else [str(candidate)]
        work_dir = candidate.parent
    else:
        command = split_command(script_name)
        if not command or not shutil.which(command[0], path=env["PATH"]):
            raise FileNotFoundError(
                f"Script '{script_name}' not found: no function in the flow's Python blocks, no file in "
                f"{settings.SCRIPTS_DIRNAME}/ and no program '{command[0] if command else ''}' on the PATH."
            )
        work_dir = project_dir

    raw_args = inputs.get("args") or inputs.get("cli_args")
    if isinstance(raw_args, str):
        command += split_command(raw_args)
    elif isinstance(raw_args, list):
        command += [str(a) for a in raw_args]

    stdout, stderr, code = await _run(command, script_name, work_dir, _with_inputs(env, inputs), timeout)
    if code != 0:
        raise ScriptExecutionException(script_name, code, _with_output("", stderr or stdout))
    try:
        return json.loads(stdout) if stdout else ""
    except json.JSONDecodeError:
        return stdout


async def _run(
    command: list[str],
    script_name: str,
    cwd: Path,
    env: dict[str, str],
    timeout: float,
    stdin: bytes | None = None,
) -> tuple[str, str, int]:
    """(stdout, stderr, exit status). A timeout or a cancelled run kills the
    whole process tree: a shell script's children must not live on.

    The process is waited for in a worker thread, not with asyncio's own
    subprocesses: those need a particular event loop, and on Windows the
    server's auto-reload (VAF_ENV=development) runs one that cannot start
    processes at all."""
    proc = subprocess.Popen(
        command,
        # Never the server's stdin: a command reading it would hang or take the terminal's input
        stdin=subprocess.PIPE if stdin is not None else subprocess.DEVNULL,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=str(cwd),
        env=env,
        start_new_session=_POSIX,  # its own process group, killed as a whole
    )
    try:
        out, err = await asyncio.to_thread(proc.communicate, stdin, timeout)
    except subprocess.TimeoutExpired:
        _kill(proc)
        await asyncio.to_thread(proc.communicate)  # reap it and close its pipes
        raise ScriptExecutionException(script_name, -1, f"Timed out after {timeout:g} seconds.") from None
    except asyncio.CancelledError:
        # The thread still waits in communicate(); it returns once the process is gone
        _kill(proc)
        raise
    decode = lambda data: (data or b"").decode("utf-8", errors="replace").strip()  # noqa: E731
    return decode(out), decode(err), proc.returncode if proc.returncode is not None else -1


def command_found(script_name: str, project_dir: Path, project_env: dict[str, str]) -> bool:
    """Whether a script step that is no Python function would find what it
    runs: a file in scripts/ or the command's program on the PATH the run
    uses (the check asks before a run, the run would fail there)."""
    scripts_dir = (project_dir / settings.SCRIPTS_DIRNAME).resolve()
    candidate = (scripts_dir / script_name).resolve()
    if candidate.is_relative_to(scripts_dir) and (candidate.is_file() or candidate.with_suffix(".py").is_file()):
        return True
    try:
        command = split_command(script_name)
    except ValueError:  # an unclosed quote
        return False
    return bool(command) and shutil.which(command[0], path=_environment(project_env)["PATH"]) is not None


def split_command(text: str) -> list[str]:
    """A command line into its words, quotes grouping. On Windows backslashes
    are path separators, not escapes: POSIX splitting made C:\\Tools\\x.exe
    'C:Toolsx.exe'."""
    if _POSIX:
        return shlex.split(text)
    words = shlex.split(text, posix=False)
    return [w[1:-1] if len(w) > 1 and w[0] == w[-1] and w[0] in "\"'" else w for w in words]


def _kill(proc: subprocess.Popen) -> None:
    """The process and everything it started."""
    try:
        if _POSIX:
            os.killpg(proc.pid, signal.SIGKILL)
        else:
            # /T: the whole tree (a cmd script's programs too), /F: without asking
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(proc.pid)], capture_output=True, check=False)
            if proc.poll() is None:
                proc.kill()
    except (ProcessLookupError, PermissionError, OSError):
        pass


def _environment(project_env: dict[str, str]) -> dict[str, str]:
    """A few system variables, then the project's .env (settings and
    secrets meant for the project's tools and scripts)."""
    env = {key: os.environ[key] for key in SYSTEM_ENV_KEYS if key in os.environ}
    env.update(project_env)
    env["PYTHONUNBUFFERED"] = "1"
    # Python scripts talk UTF-8 through the pipes, as VAF reads them; on
    # Windows they would use the code page (cp1252: umlauts garbled, emoji fail)
    env["PYTHONIOENCODING"] = "utf-8"
    user_bin = str(Path.home() / ".local" / "bin")
    if user_bin not in env.get("PATH", "").split(os.pathsep):
        env["PATH"] = os.pathsep.join(p for p in (user_bin, env.get("PATH", "")) if p)
    return env


def _with_inputs(env: dict[str, str], inputs: dict[str, Any]) -> dict[str, str]:
    """A command's inputs as environment variables. They never replace a
    variable that is already set: an input `path` must not replace PATH."""
    result = dict(env)
    for key, value in inputs.items():
        name = str(key).upper()
        if key in ("args", "cli_args") or value is None or not name.isidentifier():
            continue
        if name in result:
            logger.warning(f"Script input '{key}' not passed as ${name}: that variable is already set.")
            continue
        result[name] = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
    return result


def _with_output(error: str, output: str) -> str:
    """The error plus the last lines the script printed, which usually tell why."""
    lines = [line for line in output.splitlines() if line.strip()]
    if not lines:
        return error or "No error message."
    tail = "\n".join(lines[-MAX_OUTPUT_LINES_IN_ERROR:])
    return f"{error}\nLast output:\n{tail}" if error else tail
