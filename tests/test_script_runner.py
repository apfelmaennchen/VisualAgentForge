"""Script steps (flows/script_runner.py): inline functions, scripts/ files,
commands; results, errors, environment, timeout and cancellation."""

import asyncio
import os
import sys
import time

import pytest

from visual_agent_forge.backend.services.flows import script_runner
from visual_agent_forge.backend.services.flows.script_runner import ScriptExecutionException


def run(tmp_path, name, inputs=None, code=None, **kwargs):
    inline = {name: code} if code else None
    return asyncio.run(script_runner.run_script(name, tmp_path, inputs or {}, inline_scripts=inline, **kwargs))


def test_print_does_not_corrupt_the_result(tmp_path):
    code = "def shout(word):\n    print('debugging', word)\n    return {'loud': word.upper()}\n"
    assert run(tmp_path, "shout", {"word": "hi"}, code) == {"loud": "HI"}


def test_results_that_json_cannot_hold_become_text(tmp_path):
    code = "import datetime\ndef today():\n    return {'at': datetime.date(2026, 9, 24)}\n"
    assert run(tmp_path, "today", code=code) == {"at": "2026-09-24"}


def test_results_and_output_are_utf8_whatever_the_code_page(tmp_path):
    """Windows pipes use the code page (cp1252): no emoji, and umlauts that
    VAF would read as UTF-8 garbled. Simulated here with PYTHONIOENCODING."""
    code = "def weather(place):\n    print('checking', place)\n    return f'{place} ☀️'\n"
    payload = {"function_name": "weather", "code": code, "inputs": {"place": "Lübeck"}}
    env = {**script_runner._environment({}), "PYTHONIOENCODING": "cp1252"}
    assert asyncio.run(script_runner._run_python("weather", payload, tmp_path, env, 30)) == "Lübeck ☀️"
    # And every script gets UTF-8 pipes; a project cannot switch that off
    assert script_runner._environment({"PYTHONIOENCODING": "cp1252"})["PYTHONIOENCODING"] == "utf-8"


def test_async_functions_and_main_guards(tmp_path):
    code = (
        "import asyncio\n"
        "async def later(x):\n    await asyncio.sleep(0)\n    return x * 2\n"
        "if __name__ == '__main__':\n    raise SystemExit('not when imported')\n"
    )
    assert run(tmp_path, "later", {"x": 21}, code) == 42


def test_errors_name_the_line_and_show_the_last_output(tmp_path):
    code = "def parse(text):\n    print('got', text)\n    return int(text)\n"
    with pytest.raises(ScriptExecutionException) as err:
        run(tmp_path, "parse", {"text": "abc"}, code)
    message = str(err.value)
    assert "ValueError: invalid literal for int()" in message
    assert "(in parse, line 3 of the code block)" in message
    assert "Last output:\ngot abc" in message
    assert "runner" not in message.lower()  # no frames of the runner itself


def test_scripts_folder_files(tmp_path):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "tidy.py").write_text("def tidy(text):\n    return text.strip()\n")
    (scripts / "report.py").write_text("def main(**inputs):\n    return sorted(inputs)\n")
    assert run(tmp_path, "tidy", {"text": "  x ", "unused": 1}) == "x"  # unknown inputs are left out
    assert run(tmp_path, "report", {"b": 1, "a": 2}) == ["a", "b"]
    with pytest.raises(ValueError, match="outside"):
        run(tmp_path, "../elsewhere")


def test_python_mode_never_runs_a_command(tmp_path):
    with pytest.raises(FileNotFoundError, match="neither a function"):
        run(tmp_path, "python", execution_mode="python")


def test_commands_with_arguments_inputs_and_no_stdin(tmp_path):
    # 'python' is the test's own interpreter (uv run puts it first on the PATH): on every system
    assert run(tmp_path, "python -c \"print('hello world')\"") == "hello world"
    assert run(tmp_path, "python -c", {"args": ["import sys; print(*sys.argv[1:])", "a", "b"]}) == "a b"
    # Inputs become variables, but never replace one that is set (PATH!)
    show = "import os; print(os.environ['TOPIC'] + '|' + os.environ['PATH'])"
    topic, path = run(tmp_path, "python -c", {"args": [show], "topic": "tea", "path": "/nowhere"}).split("|", 1)
    assert topic == "tea" and path != "/nowhere"
    # A command reading stdin gets nothing instead of waiting for the server's terminal
    started = time.monotonic()
    assert run(tmp_path, "python -c \"import sys; print(sys.stdin.read())\"", timeout=10) == ""
    assert time.monotonic() - started < 5
    with pytest.raises(FileNotFoundError, match="no program 'no-such-program-vaf'"):
        run(tmp_path, "no-such-program-vaf --help")


def test_windows_paths_keep_their_backslashes(monkeypatch):
    monkeypatch.setattr(script_runner, "_POSIX", False)
    assert script_runner.split_command(r'C:\Tools\convert.exe --out "C:\My Files\a.pdf" x') == [
        r"C:\Tools\convert.exe", "--out", r"C:\My Files\a.pdf", "x"
    ]
    monkeypatch.setattr(script_runner, "_POSIX", True)
    assert script_runner.split_command("""pandoc -o 'out file.md' in.md""") == ["pandoc", "-o", "out file.md", "in.md"]


def test_scripts_see_the_project_env_but_not_vaf_settings(tmp_path, monkeypatch):
    monkeypatch.setenv("VAF_API_KEY", "server-secret")
    code = "import os\ndef env():\n    return [os.environ.get('VAF_API_KEY'), os.environ.get('SHOP_TOKEN')]\n"
    assert run(tmp_path, "env", code=code, project_env={"SHOP_TOKEN": "t0k"}) == [None, "t0k"]


@pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX")
def test_timeout_kills_the_script_and_its_children(tmp_path):
    marker = tmp_path / "child.pid"
    started = time.monotonic()
    with pytest.raises(ScriptExecutionException, match="Timed out after 1 seconds"):
        run(tmp_path, "sh -c", {"args": [f"sleep 30 & echo $! > {marker}; wait"]}, timeout=1)
    assert time.monotonic() - started < 10
    time.sleep(0.2)
    assert not _alive(int(marker.read_text()))  # the shell's child is gone too


@pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX")
def test_a_cancelled_step_does_not_leave_its_process_behind(tmp_path):
    marker = tmp_path / "script.pid"
    code = f"import os, time\ndef wait():\n    open({str(marker)!r}, 'w').write(str(os.getpid()))\n    time.sleep(30)\n"

    async def scenario():
        task = asyncio.create_task(
            script_runner.run_script("wait", tmp_path, {}, inline_scripts={"wait": code})
        )
        for _ in range(100):
            if marker.exists() and marker.read_text():
                break
            await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task

    asyncio.run(scenario())
    time.sleep(0.2)
    assert not _alive(int(marker.read_text()))


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    # A zombie still answers kill(0); it is dead for our purpose
    try:
        with open(f"/proc/{pid}/stat") as stat:
            return stat.read().split()[2] != "Z"
    except OSError:
        return True
