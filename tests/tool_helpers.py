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
        self.has_link = symlink(self.root / "s1" / "child" / "link.txt", self.outside / "secret.txt")

    def escapes(self) -> list[str]:
        return [e.format(outside=self.outside) for e in ESCAPES]


def symlink(link: Path, target: Path) -> bool:
    """Creates the symlink if the system lets us: Windows allows it only to
    administrators or in developer mode. Without it, 'link.txt' is simply a
    missing file, still refused."""
    try:
        link.symlink_to(target)
    except OSError:
        return False
    return True


@pytest.fixture
def workbench(tmp_path: Path) -> Workbench:
    return Workbench(tmp_path)


def approve_all(tool_name, args, reason=None):
    from visual_agent_forge.backend.services.approval_service import ApprovalDecision

    return ApprovalDecision(approved=True, status="approved")


def unframed(result):
    """A tool's own text without the outside-content frame the model reads
    around it (tested in test_outside_content.py); flags and data kept."""
    from visual_agent_forge.backend.forge.tools.tool_executor import EXTERNAL_TAG, ToolResult

    text = str(result)
    if not text.startswith(f"<{EXTERNAL_TAG} "):
        return result
    inner = text.split("\n", 1)[1].rsplit(f"\n</{EXTERNAL_TAG}>", 1)[0]
    return ToolResult(inner, is_error=result.is_error, data=result.data)


def run_tool(tool, project, session_id: str = "s1/child", approve=approve_all, json_output=False, **args):
    """Runs a tool the way the orchestrator does: through ToolExecutor with
    the job's context, so injection, argument validation and error
    handling are part of the test. Approvals are granted unless `approve`
    says otherwise (the gate itself is tested in test_tool_approval.py).
    `json_output` runs it as a flow's tool step does (data, not text)."""
    from visual_agent_forge.backend.forge.tools import ToolExecutor, get_tool_name

    executor = ToolExecutor(
        [tool],
        context={
            "_project": project,
            "_session_id": session_id,
            "_work_dir": project.workbench_dir,
            "_agent_id": "test_agent",
            "_approve": approve,
            "_json_output": json_output,
        },
    )
    return unframed(executor.execute(get_tool_name(tool), args))


def make_pdf(path: Path, pages: list[str]) -> Path:
    """PDF with one text page per entry ("" = page without text layer)."""
    import pymupdf

    path.parent.mkdir(parents=True, exist_ok=True)
    with pymupdf.open() as doc:
        for text in pages:
            page = doc.new_page()
            if text:
                page.insert_text((72, 72), text, fontsize=14)
        doc.save(path)
    return path


import httpx as _httpx

_REAL_HTTPX_CLIENT = _httpx.Client


def mock_http(monkeypatch, handler):
    """Routes every httpx.Client created by a tool to `handler(request)`."""
    import httpx

    def client(*args, **kwargs):
        kwargs["transport"] = httpx.MockTransport(handler)
        return _REAL_HTTPX_CLIENT(*args, **kwargs)

    monkeypatch.setattr(httpx, "Client", client)
