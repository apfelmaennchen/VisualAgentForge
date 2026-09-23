# Visual Agent Forge – notes for Claude

## Checks

- Tests: `uv run pytest -q tests` (no Ollama needed); keep them green before committing.
- UI changes: verify in a browser (Playwright with `/opt/pw-browsers`, see earlier e2e scripts' pattern:
  start `visual_agent_forge.frontend.main:app` with uvicorn on 127.0.0.1 in a thread).

## Documentation (keep it current)

- Every user-visible change updates `docs/` in the same commit:
  - `vaf` command → `docs/reference/cli.md`
  - settings → `docs/reference/configuration.md` (+ `config.py` or the template's `.env.example`)
  - flows → `docs/concepts/flows.md`; tools, approvals, safety rules → `docs/concepts/tools.md`
  - a tool added or changed → regenerate `docs/reference/tools.md` with
    `uv run vaf tools --markdown > docs/reference/tools.md` (a test checks it)
  - a dated line under "Recent changes" in `docs/README.md`
- Roadmaps in `docs/plans/` mark finished items with ✅.

## Conventions

- English comments and docstrings; explain why, not what.
- App settings only in `config.py` (`VAF_*`), project settings via `project.get_env()` and documented
  in `templates/project_template/.env.example` (`tests/test_config.py` enforces both).
- Tools touch files only through `path_resolver`, URLs only through `http_utils`.
- Shared contracts in `schemas/`; frontend talks to the backend through the REST API clients.
- The ReAct orchestrator is sensitive: change it only when necessary, with tests.
- The launcher keeps `--host ::` (IPv6).
