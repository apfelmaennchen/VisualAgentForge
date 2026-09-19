"""
Visual Agent Forge - Script Execution Service
=============================================
Provides isolated execution engines for inline Python code, dynamic disk modules,
and CLI subprocesses within flow steps. Handles path safety, environment filtering,
and execution timeout controls.

License:        SPDX-License-Identifier: MIT
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
Review Status:  Reviewed & Hardened
AI Provenance:  AI-Assisted
"""

from __future__ import annotations

import asyncio
import json
import os
import shlex
import shutil
import sys
import textwrap
from pathlib import Path
from typing import Any

from visual_agent_forge.config import settings
from visual_agent_forge.backend.core.logger import logger

class ScriptExecutionException(Exception):
    """Raised when a CLI or Python script step fails."""

    def __init__(self, script_name: str, return_code: int, stderr: str):
        self.script_name = script_name
        self.return_code = return_code
        self.stderr = stderr
        msg = f"Script '{script_name}' exited with status code {return_code}: {stderr.strip()}"
        super().__init__(msg)


class ScriptExecService:
    """
    Service responsible for loading, sandboxing, and executing script steps.
    Supports inline Python runner subprocesses, disk modules (via subprocess), and CLI binaries.
    """

    SAFE_ENV_KEYS = {
        "PATH",
        "HOME",
        "LANG",
        "LC_ALL",
        "USER",
        "TMPDIR",
        "PYTHONPATH",
        "SYSTEMROOT",
    }
    DEFAULT_TIMEOUT: float = 120.0  # seconds

    def __init__(self, scripts_dirname: str = settings.SCRIPTS_DIRNAME):
        self.scripts_dirname = scripts_dirname

    async def execute_script_step(
        self,
        job_id: str,
        script_name: str,
        project_dir: Path,
        task_inputs: dict[str, Any],
        execution_mode: str = "auto",
        inline_scripts: dict[str, str] | None = None,
        timeout: float | None = None,
    ) -> Any:
        """
        Routes and executes script step through isolated execution engines:
        1. Inline Python Block (isolated runner process via stdin)
        2. Disk Python Module (isolated runner subprocess)
        3. CLI / Shell Subprocess Execution
        """
        if not script_name:
            raise ValueError("Script step execution requested without a target script name.")

        logger.info(
            f"Executing Script Step '{script_name}' (Job: {job_id}) in mode '{execution_mode}'..."
        )

        inline_scripts = inline_scripts or {}
        exec_timeout = timeout or self.DEFAULT_TIMEOUT

        # Path 1: Inline Python Block (Executed in isolated Python runner via stdin)
        if script_name in inline_scripts and execution_mode != "cli":
            module_code = inline_scripts.get("_module", "") or inline_scripts[script_name]
            return await self._run_inline_python_runner(
                script_name, module_code, task_inputs, exec_timeout
            )

        # Sanitize and resolve scripts path under project/scripts/
        scripts_dir = (project_dir / self.scripts_dirname).resolve()
        candidate_file = (scripts_dir / script_name).resolve()

        # Path Traversal Protection
        if not candidate_file.is_relative_to(scripts_dir):
            raise ValueError(
                f"Script path '{script_name}' attempts to escape scripts directory '{scripts_dir}'."
            )

        if not candidate_file.suffix:
            python_candidate = candidate_file.with_suffix(".py")
            if python_candidate.exists():
                candidate_file = python_candidate

        # Path 2: Disk Python File module execution (Isolated Subprocess)
        if candidate_file.is_file() and candidate_file.suffix == ".py" and execution_mode != "cli":
            return await self._run_disk_python_subprocess(
                candidate_file, script_name, project_dir, task_inputs, exec_timeout
            )

        # Path 3: Disk CLI / System Process Execution
        if execution_mode == "cli" or candidate_file.is_file() or self.shutil_which(script_name):
            return await self._run_cli_subprocess(
                job_id=job_id,
                script_name=script_name,
                candidate_file=candidate_file,
                project_dir=project_dir,
                task_inputs=task_inputs,
                timeout=exec_timeout,
            )

        err_msg = (
            f"Script '{script_name}' not found as inline function, disk module, "
            f"or CLI command in '{scripts_dir}'."
        )
        raise FileNotFoundError(err_msg)

    async def _run_inline_python_runner(
        self, function_name: str, module_code: str, kwargs: dict[str, Any], timeout: float
    ) -> Any:
        """Executes inline Python code blocks in an isolated subprocess safely via stdin payload."""
        runner_code = textwrap.dedent("""
            import json, sys

            if __name__ == '__main__':
                try:
                    raw_payload = sys.stdin.read()
                    payload = json.loads(raw_payload) if raw_payload.strip() else {}
                    code, fn_name, inputs = payload.get("code", ""), payload.get("function_name", ""), payload.get("inputs", {})

                    exec_globals = {}
                    exec(code, exec_globals)

                    fn = exec_globals.get(fn_name)
                    if not fn or not callable(fn):
                        sys.stderr.write(f"Function '{fn_name}' was not defined in inline code.")
                        sys.exit(1)

                    res = fn(**inputs)
                    print(json.dumps(res))
                except Exception as exc:
                    sys.stderr.write(str(exc))
                    sys.exit(1)
        """).strip()

        payload = {"code": module_code, "function_name": function_name, "inputs": kwargs}
        return await self._execute_python_runner(
            function_name=function_name,
            runner_code=runner_code,
            payload=payload,
            kwargs=kwargs,
            timeout=timeout,
        )

    async def _run_disk_python_subprocess(
        self,
        file_path: Path,
        function_name: str,
        project_dir: Path,
        kwargs: dict[str, Any],
        timeout: float,
    ) -> Any:
        """Executes a disk-based Python script function in an isolated subprocess via standard runner wrapper."""
        runner_code = textwrap.dedent("""
            import asyncio, importlib.util, inspect, json, sys

            if __name__ == '__main__':
                try:
                    raw_payload = sys.stdin.read()
                    payload = json.loads(raw_payload) if raw_payload.strip() else {}
                    file_path, fn_name, inputs = payload.get("file_path"), payload.get("function_name"), payload.get("inputs", {})

                    spec = importlib.util.spec_from_file_location("dynamic_module", file_path)
                    if not spec or not spec.loader:
                        sys.stderr.write(f"Could not load module spec from '{file_path}'")
                        sys.exit(1)

                    module = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(module)

                    fn = getattr(module, fn_name, None) or getattr(module, "main", None)
                    if not fn or not callable(fn):
                        sys.stderr.write(f"Neither '{fn_name}' nor 'main(**kwargs)' found in '{file_path}'.")
                        sys.exit(1)

                    sig = inspect.signature(fn)
                    has_kwargs = any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values())
                    filtered = inputs if has_kwargs else {k: v for k, v in inputs.items() if k in sig.parameters}

                    res = asyncio.run(fn(**filtered)) if inspect.iscoroutinefunction(fn) else fn(**filtered)
                    print(json.dumps(res))
                except Exception as exc:
                    sys.stderr.write(str(exc))
                    sys.exit(1)
        """).strip()

        payload = {"file_path": str(file_path), "function_name": function_name, "inputs": kwargs}
        return await self._execute_python_runner(
            function_name=function_name,
            runner_code=runner_code,
            payload=payload,
            kwargs=kwargs,
            timeout=timeout,
            cwd=project_dir,
        )

    async def _execute_python_runner(
        self,
        function_name: str,
        runner_code: str,
        payload: dict[str, Any],
        kwargs: dict[str, Any],
        timeout: float,
        cwd: Path | None = None,
    ) -> Any:
        """Unified sub-process handler for running inline or disk-based Python snippets."""
        clean_env = self._get_clean_env(kwargs)
        input_bytes = json.dumps(payload).encode("utf-8")

        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            "-c",
            runner_code,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
            env=clean_env,
        )

        stdout, stderr = await self._communicate_with_timeout(
            proc, function_name, timeout, input_bytes=input_bytes
        )

        if proc.returncode != 0:
            raise ScriptExecutionException(
                script_name=function_name,
                return_code=proc.returncode or -1,
                stderr=stderr or stdout,
            )

        return self._parse_output(stdout, stderr)

    async def _run_cli_subprocess(
        self,
        job_id: str,
        script_name: str,
        candidate_file: Path,
        project_dir: Path,
        task_inputs: dict[str, Any],
        timeout: float,
    ) -> Any:
        """Executes external binary or python CLI command with sanitized environment variables."""
        if candidate_file.is_file() and candidate_file.suffix == ".py":
            base_cmd = [sys.executable, str(candidate_file)]
        elif candidate_file.is_file():
            base_cmd = [str(candidate_file)]
        else:
            base_cmd = [script_name]

        work_dir = candidate_file.parent if candidate_file.is_file() else project_dir

        extra_args: list[str] = []
        raw_args = task_inputs.get("args") or task_inputs.get("cli_args")
        if raw_args:
            if isinstance(raw_args, str):
                extra_args = shlex.split(raw_args)
            elif isinstance(raw_args, list):
                extra_args = [str(a) for a in raw_args]

        cmd = base_cmd + extra_args
        env = self._get_clean_env(task_inputs)

        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(work_dir),
            env=env,
        )

        stdout, stderr = await self._communicate_with_timeout(proc, script_name, timeout)
        if proc.returncode != 0:
            raise ScriptExecutionException(
                script_name=script_name,
                return_code=proc.returncode or -1,
                stderr=stderr or stdout,
            )

        return self._parse_output(stdout, stderr)

    async def _communicate_with_timeout(
        self,
        proc: asyncio.subprocess.Process,
        script_name: str,
        timeout: float,
        input_bytes: bytes | None = None,
    ) -> tuple[str, str]:
        """Awaits subprocess completion with stdin streaming and timeout monitoring."""
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(
                proc.communicate(input=input_bytes), timeout=timeout
            )
            stdout = stdout_bytes.decode("utf-8", errors="replace").strip()
            stderr = stderr_bytes.decode("utf-8", errors="replace").strip()
            return stdout, stderr
        except TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise ScriptExecutionException(
                script_name=script_name,
                return_code=-1,
                stderr=f"Script execution timed out after {timeout} seconds.",
            ) from exc

    def _get_clean_env(self, task_inputs: dict[str, Any]) -> dict[str, str]:
        """Creates a sanitized environment dictionary with explicit input variables."""
        env = {k: v for k, v in os.environ.items() if k in self.SAFE_ENV_KEYS}
        env["PYTHONUNBUFFERED"] = "1"

        user_bin = str(Path.home() / ".local" / "bin")
        if user_bin not in env.get("PATH", ""):
            env["PATH"] = f"{user_bin}:{env.get('PATH', '')}"

        for key, val in task_inputs.items():
            if key in ("args", "cli_args") or val is None:
                continue
            env_key = key.upper()
            env[env_key] = json.dumps(val) if isinstance(val, (dict, list)) else str(val)

        return env

    def _parse_output(self, stdout: str, stderr: str) -> Any:
        """Parses output into JSON structure when applicable, otherwise returning raw string."""
        cleaned = stdout.strip()
        if not cleaned:
            return ""
        try:
            return json.loads(cleaned)
        except json.JSONDecodeError:
            return stdout

    @staticmethod
    def shutil_which(cmd: str) -> str | None:
        """Resolves binary executables in system PATH or ~/.local/bin."""
        user_bin = str(Path.home() / ".local" / "bin")
        path = f"{user_bin}:{os.environ.get('PATH', '')}"
        return shutil.which(cmd, path=path)