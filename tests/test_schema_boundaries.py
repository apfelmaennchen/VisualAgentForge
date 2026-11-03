"""One place for what goes over the API: every endpoint answers with a
model from visual_agent_forge.schemas, that package imports nothing from
the backend or frontend, and the frontend nothing from the backend.
backend/schemas holds backend-only models (parsed files, run-time context)."""

import ast
from pathlib import Path

import visual_agent_forge
from visual_agent_forge.backend.api.v1.router import api_router

PACKAGE = Path(visual_agent_forge.__file__).parent


def imports(folder: Path) -> list[tuple[str, str]]:
    found = []
    for path in folder.rglob("*.py"):
        for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
            if isinstance(node, ast.ImportFrom) and node.module:
                found.append((path.relative_to(PACKAGE).as_posix(), node.module))
            elif isinstance(node, ast.Import):
                found += [(path.relative_to(PACKAGE).as_posix(), a.name) for a in node.names]
    return found


def test_endpoints_answer_with_shared_contracts():
    outside = sorted(
        f"{route.path}: {route.response_model.__module__}.{route.response_model.__name__}"
        for route in api_router.routes
        if getattr(route, "response_model", None) is not None
        and hasattr(route.response_model, "__module__")
        and not route.response_model.__module__.startswith("visual_agent_forge.schemas")
    )
    assert outside == []


def test_shared_contracts_stand_alone():
    wrong = [(f, m) for f, m in imports(PACKAGE / "schemas")
             if m.startswith(("visual_agent_forge.backend", "visual_agent_forge.frontend", "visual_agent_forge.config"))]
    assert wrong == []


def test_the_frontend_does_not_reach_into_the_backend():
    """Views and API clients talk to the backend over the API only. The
    exceptions: main.py assembles the app (mounts the API), and the logger
    is VAF's one log for both sides."""
    wrong = [(f, m) for f, m in imports(PACKAGE / "frontend")
             if m.startswith("visual_agent_forge.backend")
             and f != "frontend/main.py" and m != "visual_agent_forge.backend.core.logger"]
    assert wrong == []
