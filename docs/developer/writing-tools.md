# Writing a tool

A tool is a Python function that agents call and flows run as a `tool`
step: `read_file`, `smtp_send_email` and `websearch` are tools. This page
shows how to add one, using a small example. It is for developers working on
VAF itself; users pick tools in an agent file (`tools:`), see
[Tools](../concepts/tools.md).

## The shape of a tool

A tool is a module function in `src/visual_agent_forge/backend/forge/tools/library/`,
decorated with `@ollama_tool`. A word counter as an example:

```python
"""
Visual Agent Forge - Word Count
===============================
Counts the words of a text file in the work or knowledge folder: a quick
look at how long a draft got, and data a flow can compare.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
"""

from __future__ import annotations

from typing import Annotated, Any

from pydantic import Field

from visual_agent_forge.backend.forge.tools.path_resolver import display_path, resolve_input_path
from visual_agent_forge.backend.forge.tools.tool_decorator import ollama_tool
from visual_agent_forge.backend.schemas.project import ProjectContext
from visual_agent_forge.schemas.tools import ToolCategory


@ollama_tool(
    category=ToolCategory.DOCUMENTS,
    name="count_words",
    description=(
        "Counts the words and lines of a text file (Markdown, text) in the work or knowledge "
        "folder."
    ),
    data_note="{file, words, lines}",
    read_only=True,
)
def count_words(
    _project: ProjectContext,
    _session_id: str,
    file_path: Annotated[str, Field(description="File name or path relative to the work or knowledge folder")],
    _json_output: bool = False,
) -> str | dict[str, Any]:
    path = resolve_input_path(_project, _session_id, file_path, extensions={".md", ".txt"})
    text = path.read_text(encoding="utf-8", errors="replace")
    counts = {"file": display_path(_project, path), "words": len(text.split()), "lines": text.count("\n") + 1}
    if _json_output:
        return counts
    return f"'{path.name}' has {counts['words']:,} words on {counts['lines']:,} lines."
```

What the parts do:

- **Parameters without `_`** are what the model fills in. Their type and
  `Field(description=...)` become the JSON schema the model sees; every
  parameter needs a description (`tests/test_tool_reference.py`). Defaults
  make a parameter optional. Write descriptions for a small model: what to
  pass, with an example.
- **Parameters with `_`** are injected by VAF, never set by the model
  (arguments starting with `_` that a model sends are dropped). Declare
  only the ones you need:

  | Parameter | What it is |
  |---|---|
  | `_project` | the `ProjectContext`: paths, `get_env()` for the project's `.env` |
  | `_session_id` | the session, so files go into its work folder |
  | `_work_dir` | the project's workbench folder |
  | `_agent_id`, `_job_id`, `_flow_exec_id` | who calls: the agent, the job or flow step, the flow run |
  | `_num_ctx` | the calling agent's context in tokens (chat only; `read_file` sizes its pieces by it) |
  | `_json_output` | `True` in a flow's tool step: return data instead of text (below) |
  | `_event_loop` | the server's loop, for tools that start async work (`run_sub_agent`, `start_flow`) |

- **The return value** is text for a model. With `_json_output` the tool
  returns a dict or list that the flow reads as `{{ steps.<id>.words }}`.
- **Errors are raised**, not returned: `raise ValueError("…")` with a
  sentence the model can act on ("'x.pdf' is not a text file: use
  read_file for PDFs"). The executor turns it into an error result, the
  model reads it and tries again, a flow step fails with it.

## The decorator

`@ollama_tool(...)` in `tool_decorator.py` builds the schema and keeps the
facts the rest of VAF reads:

| Argument | Meaning |
|---|---|
| `name`, `description` | what the model sees. The first sentence is the short text in selectors and the builder's list, so it should stand on its own |
| `category` | required: the group in the reference and the UI (`ToolCategory`: mail, spreadsheets, documents, knowledge, web, places, agent) |
| `data_note` | required for tools usable in flows: what a flow gets. Data as `{field, list: [{field}]}`, text as `text: …`; a field that needs an argument is written `<field> only with <argument>` |
| `read_only` | the tool changes nothing: a watch trigger may call it unattended |
| `requires_approval` | `True`, or a function of the arguments (e.g. only for non-GET requests); then also `approval_note` in words |
| `approval_after_external` | asks once outside content is in the conversation (`memory_store_fact`) |
| `external_content` | the result brings text from outside (a file, page, mail): the model gets it framed as data |
| `safe_when_fixed` | arguments that decide where the effect goes (`smtp_send_email`'s recipients): written as fixed values in a flow, its step needs no review |
| `in_flows`, `flow_note` | `in_flows=False` for tools that only help a model think (skills, sub-agents), with a `flow_note` that says what a flow uses instead |

## Rules every tool follows

These keep a prompt injection from turning an agent against its user, and
make tools behave the same in a chat and in a flow:

- **Files only through `path_resolver`**: `resolve_input_path` (read from
  the session hierarchy or the knowledge folder), `resolve_write_path` and
  `session_output_path` (write into the session's work folder),
  `copy_on_write_path` (change a shared file by copying it first),
  `project_folder` (filing in the project's own folders). Never open a path
  the model wrote directly: `..`, symbolic links and other sessions are
  handled there.
- **URLs only through `http_utils`**: `validate_public_url` and
  `public_request_hooks` keep requests on public hosts (not the VAF API,
  not the local network, also not via a redirect); `read_limited` caps a
  download. API keys go only to the hosts in `<NAME>_HOSTS`, see
  `generic_api_request`.
- **Settings** a tool reads come from the project: `_project.get_env("IMAP_SERVER")`,
  documented in `templates/project_template/.env.example`
  (`tests/test_config.py`). The tool reference lists them by reading the
  module.
- **In a flow, no silent cut**: a chat model reads "[… 400 more rows]" and
  asks for more; a flow would go on with part of the data unseen. With
  `_json_output`, return everything or raise an error that says how to
  read the rest (`analyze_tabular_file` and its row ranges).
- **The same shape every time**: a field is always there or marked
  `only with <argument>` in `data_note`, never "sometimes". The builder and
  the flow check rely on it.
- **Mind the context**: return what the model needs, not everything.
  Summaries, the first part with a "call again with start=…", an outline
  first; big results go into a file of the work folder (`get_flow_run`'s
  `save_as`).

## Registering it

1. Import the function in `_load_tool_registry()` in
   `src/visual_agent_forge/backend/forge/tools/__init__.py` and add it to
   `all_tools` (and to `default_tools` only if every agent should have it).
2. Agents get it by name in their file (`tools: [count_words]`); built-in
   agents and template agents list theirs in their own files.
3. Regenerate the reference: `uv run vaf tools --markdown > docs/reference/tools.md`
   (a test compares it).

## Testing it

`tests/tool_helpers.py` has a `workbench` fixture (a project with session
folders and an escape attempt or two) and `run_tool`, which runs a tool
through the `ToolExecutor` like an agent's call: injection, argument
validation, approvals and errors included.

```python
from tool_helpers import run_tool, workbench  # noqa: F401  (fixture)
from visual_agent_forge.backend.forge.tools.library.word_count_tool import count_words


def test_counts_words_in_text_and_as_data(workbench):
    (workbench.root / "s1" / "child" / "draft.md").write_text("one two three\nfour")
    assert "4 words on 2 lines" in str(run_tool(count_words, workbench.project, file_path="draft.md"))
    data = run_tool(count_words, workbench.project, json_output=True, file_path="draft.md").data
    assert data["words"] == 4


def test_refuses_what_it_cannot_read(workbench):
    assert run_tool(count_words, workbench.project, file_path="../../s2/secret.txt").is_error
```

Test what a model gets wrong as well: a wrong path, a missing file, an
argument in the wrong type. The tests run without Ollama
(`uv run pytest -q tests`) on Linux, macOS and Windows; CI also runs
`uvx ruff@0.17.6 check src tests` (unused imports, undefined names) and
`uv run --with mypy==2.4.1 mypy` (types of the schemas, endpoints and core).

## Documentation

A new or changed tool updates, in the same commit: `docs/reference/tools.md`
(generated), `docs/concepts/tools.md` when it changes approvals or safety
rules, a line in *Recent changes* (`docs/README.md`) and its manual checks
in `docs/plans/test_plan.md`. The project's `CLAUDE.md` lists these rules for
whoever works on VAF.
