"""The UI's NiceGUI storage lives in the data folder, not in the folder VAF
was started from (which may belong to another user)."""

import os
import subprocess
import sys
from pathlib import Path

CODE = "import visual_agent_forge.frontend.main; from nicegui.storage import Storage; print(Storage.path)"


def _storage_path(tmp_path: Path, **extra: str) -> Path:
    start = tmp_path / "start"
    start.mkdir()
    env = {k: v for k, v in os.environ.items() if k != "NICEGUI_STORAGE_PATH"}
    env.update(VAF_DIR=str(tmp_path / "data"), **extra)
    out = subprocess.run([sys.executable, "-c", CODE], cwd=start, env=env,
                         capture_output=True, text=True, check=True, timeout=120)
    return Path(out.stdout.strip().splitlines()[-1])


def test_storage_is_in_the_data_folder(tmp_path):
    assert _storage_path(tmp_path) == (tmp_path / "data" / ".nicegui").resolve()


def test_a_storage_path_set_by_the_user_is_kept(tmp_path):
    own = tmp_path / "own"
    assert _storage_path(tmp_path, NICEGUI_STORAGE_PATH=str(own)) == own.resolve()
