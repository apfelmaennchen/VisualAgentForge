# Visual Agent Forge – notes for Claude

## Checks

- Tests: `uv run pytest -q tests` (no Ollama needed); keep them green before committing.
  CI (`.github/workflows/tests.yml`) runs them on Linux, macOS and Windows (a push to a branch
  without PR: Linux only, to save Actions minutes; push in batches): no `sh`, `cat` or
  `/proc` in tests without a skip for the other systems; commands via `python -c`.
- Lint: `uvx ruff@0.17.6 check src tests` (rules in `pyproject.toml`; CI runs it too).
- Types: `uv run --with mypy==2.4.1 mypy` checks `schemas/`, `backend/api/`, `backend/core/`
  (`[tool.mypy]` in `pyproject.toml`; CI runs it too). Windows-only code under
  `if sys.platform == "win32":`, so it is checked for Windows only.
- UI changes: verify in a browser (Playwright with `/opt/pw-browsers`, see earlier e2e scripts' pattern:
  start `visual_agent_forge.frontend.main:app` with uvicorn on 127.0.0.1 in a thread).

## Documentation (keep it current)

- Every user-visible change updates `docs/` in the same commit:
  - `vaf` command → `docs/reference/cli.md`
  - settings → `docs/reference/configuration.md` (+ `config.py` or the template's `.env.example`)
  - flows → `docs/concepts/flows.md`, triggers → `docs/concepts/triggers.md`; tools, approvals, safety rules → `docs/concepts/tools.md`
  - a tool added or changed → regenerate `docs/reference/tools.md` with
    `uv run vaf tools --markdown > docs/reference/tools.md` (a test checks it)
  - a line under the day's `### date` in "Recent changes" in `docs/README.md` (days older than two
    weeks move to `docs/changelog.md`)
  - its manual checks (what needs a real Ollama, real files or real time) in a dated section of
    `docs/plans/test_plan.md`; a change to a way users take (install, first run, a template flow,
    safety) also updates `docs/plans/release_test_plan.md`
- The docs pages are also the agents' help (built-in skill `vaf_help`): a new page needs a row in the
  page map of `src/visual_agent_forge/builtin_skills/vaf_help/SKILL.md`, a new top-level docs folder a
  `force-include` entry in `pyproject.toml` (`tests/test_vaf_help_skill.py` checks both).
  Agents read long pages section by section: no section's own text over 16,000 characters (same test;
  "Recent changes" has a `### date` heading per day).
- Roadmaps in `docs/plans/` mark finished items with ✅.

## Conventions

- English comments and docstrings; explain why, not what.
- No module over about 800 lines: new code goes into a module of its own
  by subject rather than into a large one, and a large module a change
  touches is split by subject first (pure moves, tests unchanged; the list
  of the large ones in `docs/plans/roadmap.md`, E item 5).
- App settings only in `config.py` (`VAF_*`), project settings via `project.get_env()` and documented
  in `templates/project_template/.env.example` (`tests/test_config.py` enforces both).
- Tools touch files only through `path_resolver`, URLs only through `http_utils`.
- Tools in flows (the builder and the flow check read their contract):
  - a `data_note` (a test enforces it): `{fields, list: [{fields}]}` for data, `text: …` for text;
    a field that needs an argument is written `<field> only with <argument>`;
  - the same shape every time (a field there or marked `only with`, never "sometimes");
  - in a flow (`_json_output`) an error instead of a silent cut or clamp (a chat model reads on,
    a flow would go on with part of the data unseen).
- Shared contracts in `schemas/` (every endpoint's request and response model; pydantic and the
  standard library only); `backend/schemas/` holds backend-only models (parsed agent, task and
  skill files, `ProjectContext`, telemetry). The frontend talks to the backend through the REST
  API clients, which return the `schemas/` models (`tests/test_schema_boundaries.py`).
- Functions or classes:
  - Module functions by default: stateless work (loaders, parsers, building a job, services that
    get the DB session as a parameter, tools, endpoints).
  - A class only for state that lives across calls: an object per run (`ReActOrchestrator`,
    `StreamSequencer`, `AgentJobRun`, `FlowExecutorService`), an in-process registry with one
    module-level instance (`broadcaster`, `approval_registry`, `flow_run_manager`), or one
    interface with several implementations (flow step handlers).
  - Data: pydantic models for contracts (`schemas/`), dataclasses for internal records.
  - No classes of only static/class methods: a module of functions, imported as a module
    (`from ...core import skill_loader`, then `skill_loader.load_from_file(...)`). The remaining
    ones (`SystemPromptBuilder`, `FlowLoaderService`) change when their area is reviewed.
- The ReAct orchestrator is sensitive: change it only when necessary, with tests.
- The server listens on localhost, IPv4 and IPv6 (`VAF_HOST=localhost`: 127.0.0.1 and ::1);
  other addresses only through `VAF_HOST` (the UI has no login). Keep both families.
