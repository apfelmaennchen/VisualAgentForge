"""Document previews for the inspector: GET /files/preview/... renders a PDF
page as PNG (page count in a header) or returns an image, with the file
API's path rules; the frontend finds the documents tools name."""

import asyncio

import httpx
import pymupdf
from fastapi import FastAPI

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import files as files_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.frontend.api_clients.backend_api_client.files_client import FilesClient
from visual_agent_forge.frontend.components.file_preview import find_documents


def two_page_pdf(path):
    document = pymupdf.open()
    for text in ("first", "second"):
        document.new_page().insert_text((72, 72), text)
    document.save(path)


def previews(project, *calls):
    app = FastAPI()
    app.include_router(files_endpoint.router, prefix="/api/v1/files")
    app.dependency_overrides[get_current_project] = lambda: project

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app)) as client:
            files = FilesClient(client, "http://t")
            return [await files.preview(*args, **kwargs) for args, kwargs in calls]

    return asyncio.run(run())


def test_pdf_pages_and_images(tmp_path):
    project = make_project(tmp_path)
    (tmp_path / "workbench" / "flow-1").mkdir(parents=True)
    two_page_pdf(tmp_path / "workbench" / "flow-1" / "invoice.pdf")
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "chart.svg").write_text('<svg xmlns="http://www.w3.org/2000/svg"/>')

    first, second, missing_page, svg = previews(
        project,
        (("workbench", "flow-1/invoice.pdf"), {}),
        (("workbench", "flow-1/invoice.pdf"), {"page": 2}),
        (("workbench", "flow-1/invoice.pdf"), {"page": 3}),
        (("knowledge", "chart.svg"), {}),
    )
    assert first[0].startswith(b"\x89PNG") and first[1] == "image/png" and first[2] == 2 and first[3] is None
    assert second[0].startswith(b"\x89PNG") and second[0] != first[0]
    assert missing_page[0] is None and "the document has 2" in missing_page[3]
    assert svg[0].startswith(b"<svg") and svg[1].startswith("image/svg+xml") and svg[2] == 1


def test_path_rules_and_types(tmp_path):
    project = make_project(tmp_path)
    (tmp_path / "workbench").mkdir()
    (tmp_path / "secret.pdf").write_bytes(b"%PDF")
    (tmp_path / "workbench" / "notes.txt").write_text("x")
    (tmp_path / "agents").mkdir()
    (tmp_path / "agents" / "a.pdf").write_bytes(b"%PDF")

    escape, text_file, agents, missing = previews(
        project,
        (("workbench", "../secret.pdf"), {}),
        (("workbench", "notes.txt"), {}),
        (("agents", "a.pdf"), {}),
        (("workbench", "gone.pdf"), {}),
    )
    assert escape[0] is None and escape[3]  # refused (the URL is normalised or the path check says no)
    assert text_file[0] is None and "No preview for '.txt'" in text_file[3]
    assert agents[0] is None and "work and knowledge files" in agents[3]
    assert missing[0] is None and "not found" in missing[3]


def test_documents_are_found_in_tool_results():
    steps = [
        {"type": "tool", "name": "render_typst", "args": {"output_name": "cv.pdf"},
         "result": "Rendered workbench/s1/cv.pdf."},
        {"type": "tool", "name": "render_typst", "result": "Rendered workbench/s1/chart-1.png, workbench/s1/chart-2.png (2 pages)."},
        {"type": "tool", "name": "analyze_pdf_file", "result": "Read knowledge/contracts/terms.pdf: 3 pages"},
    ]
    answer = "Done: workbench/s1/cv.pdf (see above). Also notes in workbench/s1/notes.txt."
    assert find_documents([steps, answer]) == [
        ("workbench", "s1/cv.pdf"),
        ("workbench", "s1/chart-1.png"),
        ("workbench", "s1/chart-2.png"),
        ("knowledge", "contracts/terms.pdf"),
    ]
    assert find_documents(["nothing here", {"a": [1, None]}]) == []


def test_example_paths_in_skills_and_thinking_are_no_documents():
    """Trico loaded run_flows, whose instructions show an example path: the
    answer got a chip for a file that does not exist."""
    steps = [
        {"type": "tool", "name": "load_skill_profile", "args": {"skill_name": "run_flows"},
         "result": "Pass the news on (the documents by their path, e.g. `workbench/flow-.../invoice-2026-018.pdf`)."},
        {"type": "thinking", "content": "The skill mentions workbench/flow-x/invoice-2026-018.pdf as an example."},
        {"type": "tool", "name": "start_flow", "result": "Started compare_decision_agent (run 1a2b)."},
    ]
    assert find_documents([steps, "It runs in the background."]) == []
    rendered = [*steps, {"type": "tool", "name": "render_typst", "result": "Rendered workbench/s1/letter.pdf."}]
    assert find_documents([rendered]) == [("workbench", "s1/letter.pdf")]


def test_a_draft_written_by_a_tool_is_a_document_a_read_note_is_not():
    from visual_agent_forge.frontend.components.file_preview import find_documents

    steps = [
        {"type": "tool", "name": "read_file", "result": "File 'notes.md' (workbench/trico/notes.md), 300 characters:"},
        {"type": "tool", "name": "write_text_file", "result": "Saved workbench/trico/blueprint.md (1,200 characters)."},
        {"type": "tool", "name": "edit_text_file", "is_error": True, "result": "Saved workbench/trico/broken.md"},
    ]
    assert find_documents([steps]) == [("workbench", "trico/blueprint.md")]
    # A flow's result saved as a file shows; a report naming the run's Markdown files does not
    flow = [
        {"type": "tool", "name": "get_flow_run", "result": "Flow 'X' completed. Documents: workbench/f1/notes.md"},
        {"type": "tool", "name": "get_flow_run", "result": "Saved the result as workbench/trico/book.md (52,300 "
                                                            "characters). Read it with read_file"},
    ]
    assert find_documents([flow]) == [("workbench", "trico/book.md")]


def test_a_preview_runs_no_script(tmp_path):
    """An SVG may hold JavaScript (a model can write one): opened on its own
    in the browser, the preview's sandbox keeps it from running on VAF's
    address."""
    project = make_project(tmp_path)
    (tmp_path / "knowledge").mkdir()
    (tmp_path / "knowledge" / "x.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg"><script>alert(1)</script></svg>')
    app = FastAPI()
    app.include_router(files_endpoint.router, prefix="/api/v1/files")
    app.dependency_overrides[get_current_project] = lambda: project

    async def run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t") as client:
            return await client.get("/api/v1/files/preview/knowledge/x.svg")

    response = asyncio.run(run())
    assert response.status_code == 200 and response.headers["content-security-policy"] == "sandbox"
