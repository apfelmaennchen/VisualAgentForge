"""Shared fixtures for tool tests: a project with a workbench tree.

    <tmp>/outside/secret.txt              never readable
    workbench/root.txt                    readable from every session
    workbench/s1/a.txt, s1/sub/deep.txt   session s1
    workbench/s1/child/c.txt              sub-session s1/child
    workbench/s1/other/o.txt              sibling sub-session s1/other
    workbench/s2/secret.txt               another session
    workbench/s1/child/link.txt -> outside/secret.txt (symlink)
"""

from __future__ import annotations

from pathlib import Path

import pytest

from flow_helpers import make_project

# Paths an LLM might try to escape with, relative to session "s1/child"
ESCAPES = [
    "../../s2/secret.txt",
    "../other/o.txt",
    "../sub/deep.txt",
    "{outside}/secret.txt",
    "../../../../outside/secret.txt",
    "link.txt",
    "/etc/passwd",
]


class Workbench:
    def __init__(self, tmp_path: Path) -> None:
        self.project = make_project(tmp_path)
        self.root = Path(self.project.workbench_dir)
        self.outside = tmp_path / "outside"
        files = {
            self.outside / "secret.txt": "TOP SECRET",
            self.root / "root.txt": "root file",
            self.root / "s1" / "a.txt": "a",
            self.root / "s1" / "sub" / "deep.txt": "deep",
            self.root / "s1" / "child" / "c.txt": "c",
            self.root / "s1" / "other" / "o.txt": "o",
            self.root / "s2" / "secret.txt": "other session",
        }
        for path, text in files.items():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")
        (self.root / "s1" / "child" / "link.txt").symlink_to(self.outside / "secret.txt")

    def escapes(self) -> list[str]:
        return [e.format(outside=self.outside) for e in ESCAPES]


@pytest.fixture
def workbench(tmp_path: Path) -> Workbench:
    return Workbench(tmp_path)
