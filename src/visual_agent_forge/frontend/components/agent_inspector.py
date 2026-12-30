import re
from typing import Any, Optional
from ruamel.yaml import YAML
from nicegui import ui

from visual_agent_forge.frontend.components.definition_files import (
    CHIP_CLASSES,
    CHIP_PROPS,
    flows_of,
    usage_badge,
    definition_path,
    delete_button,
    delete_definition,
    notify_changed,
)
from visual_agent_forge.frontend.components.frontmatter_document import FrontmatterDocument, FrontmatterError
from visual_agent_forge.frontend.components.agent_context_panel import ContextCostPanel
from visual_agent_forge.frontend.components.system_prompt_dialog import show_system_prompt
from visual_agent_forge.frontend.components.skill_picker import SkillPicker
from visual_agent_forge.frontend.components.tool_picker import ALL, ToolPicker
from visual_agent_forge.config import settings
from visual_agent_forge import measured_options
from visual_agent_forge.schemas.models import CLOUD_SETTING, MODEL_ALIASES, is_cloud_model, resolve_model


def preload_hint(agent_text: str) -> str:
    """Why 'Preload skills' does nothing for this agent, if it does not."""
    try:
        doc = FrontmatterDocument(agent_text)
    except FrontmatterError:
        return ""
    if not doc.get(["preload_skills"]):
        return ""
    skills = doc.get(["skills"]) or []
    if "*" in skills:
        return "Preload skills needs a list of skills, not '*' (that would put every skill into every call)."
    if not skills:
        return "Preload skills: the agent has no skills."
    return ""


class AgentInspectorEditor:
    """
    Handles fetching, rendering, validating, and saving agent markdown configuration files
    inside the right-side inspector panel.
    """

    DEFAULT_MODEL = settings.DEFAULT_MODEL
    DEFAULT_MAX_TURNS = settings.DEFAULT_MAX_TOOL_TURNS

    def __init__(self, container: ui.column, api_client: Any, ollama_client_cls: Any, card_cls: Any):
        self.container = container
        self.api_client = api_client
        self.ollama_client_cls = ollama_client_cls
        self.card_cls = card_cls
        self.current_agent_id: Optional[str] = None
        self.card: Optional[Any] = None
        self.exists = False  # a file of the project (a project copy of a built-in agent too)
        self.builtin = False  # ships with VAF
        self._notes: Optional[ui.label] = None

    # TODO Check if default / fallback agent content is needed
    def _get_default_content(self, agent_id: str) -> str:
        """Generates fallback markdown content with frontmatter if file is missing."""
        return (
            f"---\n"
            f"name: {agent_id}\n"
            f"model: {self.DEFAULT_MODEL}\n"
            f"max_tool_turns: {self.DEFAULT_MAX_TURNS}\n"
            f"tools: []\n"
            f"skills: []\n"
            f"options:\n"
            f"  num_ctx: default\n"
            f"---\n\n"
            f"# System Prompt\n"
            f"You are a helpful AI assistant."
        )

    def _extract_requested_model(self, md_content: str) -> Optional[str]:
        """Parses the YAML frontmatter to extract the assigned model name."""
        yaml = YAML(typ='rt')
        pattern = r'^---\s*\n(.*?)\n---\s*\n?(.*)$'
        match = re.search(pattern, md_content.replace('\r\n', '\n').strip(), re.DOTALL)

        if match:
            try:
                data = yaml.load(match.group(1))
                if isinstance(data, dict):
                    return data.get("model")
            except Exception:
                pass
        return None

    def _page_alive(self) -> bool:
        """False once the page is gone, e.g. reloaded by a project switch
        while this inspector was still waiting for Ollama."""
        return not (self.container.is_deleted or self.container.client.is_deleted)

    async def _fetch_ollama_models(self) -> tuple[list[str], Optional[str]]:
        """Retrieves locally installed models from Ollama."""
        async with self.ollama_client_cls() as ollama:
            (local_models, _), ollama_err = await ollama.get_local_models()
            if ollama_err:
                if self._page_alive():
                    # Called from a background task: notify needs an explicit slot
                    with self.container:
                        ui.notify(f"Ollama Warning: {ollama_err}", type='warning', icon='warning')
                return [], ollama_err
            return list(local_models), None

    def _update_preload_hint(self, text: str) -> None:
        if getattr(self, "_preload_hint", None) is None:  # before the label exists
            return
        self._preload_hint.set_text(preload_hint(text))
        if getattr(self, "_context_panel", None) is not None:
            self._context_panel.update(text)

    async def _fetch_skill_infos(self) -> list:
        """The project's and the built-in skills with description and tags."""
        skills, err = await self.api_client.skills.fetch_infos()
        if err:
            with self.container:
                ui.notify(f"⚠️ Skills error: {err}", color="warning")
            return []
        return skills

    async def _fetch_tool_infos(self) -> list:
        """All tools with category and explanation, in category order."""
        infos, err = await self.api_client.tools.fetch_infos()
        if err:
            with self.container:
                ui.notify(f"⚠️ Tools error: {err}", color="warning")
            return []
        return infos

    async def save_agent(self, filename: str):
        """Saves current card content back to the backend API."""
        if not self.card or self.card.blocks_save():
            return

        updated_content = self.card.get_full_content()
        _, upload_err = await self.api_client.files.save_file_content(
            file_type="agents",
            filename=filename,
            content=updated_content
        )
        if upload_err:
            ui.notify(f"Error saving {filename}: {upload_err}", type='negative', icon='error')
        else:
            ui.notify(f"Successfully saved {filename}", type='positive', icon='check_circle')
            if self._notes is not None:
                self._notes.set_visibility(False)  # saved: no longer "not saved yet"
            created = not self.exists and not self.builtin
            first_copy = self.builtin and not self.exists
            self.exists = True
            # e.g. the Agents view and the chats reload their agent lists
            notify_changed("agents", filename.removesuffix(".md"), "created" if created else "saved")
            if first_copy:
                await self.render(filename.removesuffix(".md"))  # header: project copy, reset button

    async def delete_agent(self):
        if self.current_agent_id and await delete_definition(
            self.api_client, "agents", self.current_agent_id
        ):
            if self.builtin:
                # The project copy is gone: the built-in agent is back
                notify_changed("agents", self.current_agent_id, "saved")
                await self.render(self.current_agent_id)
                return
            self.card = None
            self.container.clear()
            self.container.set_visibility(False)

    def render_header(self, filename: str, used_in: list[str] | None = None, md_content: str = ""):
        """Renders the top bar containing action buttons; the flows using the
        agent and its token cost as chips (details on a click)."""
        with ui.row().classes(
                'w-full items-center justify-between pb-2 mb-3 border-b border-slate-200 flex-none h-[42px] no-wrap'):
            with ui.row().classes('items-center gap-2 no-wrap min-w-0 overflow-hidden'):
                ui.label('AGENT').classes('text-xs font-bold text-slate-400 tracking-wider')
                ui.label(f'agents/{filename}').classes('text-[10px] font-mono text-slate-400 truncate')
                usage_badge(used_in)
                if getattr(self, "_context_panel", None) is not None:
                    self._context_panel.render_badge(md_content)
                ui.button("System prompt", on_click=lambda: show_system_prompt(
                    self.api_client, lambda: self.card.get_full_content())).props(CHIP_PROPS).classes(
                    CHIP_CLASSES).tooltip(
                    "System prompt as sent: built as a run builds it, with what VAF adds to this file")
                if self.builtin:
                    ui.badge('project copy' if self.exists else 'built-in', color='grey-6').props('outline').tooltip(
                        'Replaces the built-in agent of the same name; delete it to get the built-in one back'
                        if self.exists else 'Ships with VAF and improves with its updates; saving creates a project copy'
                    )

            with ui.row().classes('items-center gap-1 no-wrap flex-none'):
                ui.button(
                    'Save',
                    icon='save',
                    on_click=lambda: self.save_agent(filename)
                ).props('dense flat color=primary').classes('text-xs font-semibold')

                if self.exists and self.builtin:
                    ui.button(icon='restart_alt', on_click=self.delete_agent).props(
                        'flat round dense size=sm color=grey-8'
                    ).tooltip('Reset to built-in: delete the project copy')
                elif self.exists:
                    delete_button(self.delete_agent, 'Delete this agent')

                ui.button(
                    icon='close',
                    on_click=lambda: self.container.set_visibility(False)
                ).props('flat round dense color=grey-7').tooltip('Close panel')

    def text_of(self, agent_id: str) -> str | None:
        """The text shown for `agent_id`, with unsaved edits; None if the
        inspector shows something else (also after another inspector replaced it)."""
        if self.card is None or getattr(self.card, "is_deleted", False) or self.current_agent_id != agent_id:
            return None
        return self.card.get_full_content()

    async def render(self, agent_id: str = "vaf_default", content: str | None = None):
        """Main entry point to populate the inspector container with the agent
        configuration card. `content` (an agent file taken over from a chat
        answer) replaces the file's text without saving it, also for an
        agent that does not exist yet."""
        self.current_agent_id = agent_id
        self.container.clear()

        # Agents may sit in sub-folders of agents/; the id is the file name
        filename = await definition_path(self.api_client, "agents", agent_id)

        # 1. The project's file, or the built-in agent's
        agent_file, _ = await self.api_client.agents.fetch_file(agent_id)
        self.builtin = bool(agent_file and agent_file.builtin)
        self.exists = bool(agent_file) and (not self.builtin or agent_file.overridden)
        saved = agent_file.content if agent_file else None
        md_content = content if content is not None else saved
        if not md_content:
            md_content = self._get_default_content(agent_id)
        notes = []
        if content is not None:
            notes.append("Taken over (from a chat or a build), not saved yet.")
        if not agent_file:
            notes.append(f"New agent: saving creates agents/{filename}.")

        # 2. Fetch local Ollama models
        local_models, _ = await self._fetch_ollama_models()
        skill_infos = await self._fetch_skill_infos()
        skill_picker = SkillPicker(skill_infos)
        available_skills = [ALL] + skill_picker.names
        tool_infos = await self._fetch_tool_infos()
        if not self._page_alive():
            return
        picker = ToolPicker(tool_infos)
        # In category order, as in the picker; '*' first (all tools)
        available_tools = [ALL] + [info.name for info in tool_infos]

        # 3. Validate if current model is installed locally; the aliases
        # 'default' / 'default-vision' / 'default-builder' stand for the configured models
        requested_model = self._extract_requested_model(md_content)
        resolved_model = resolve_model(
            requested_model, settings.DEFAULT_MODEL, settings.DEFAULT_VISION_MODEL, settings.BUILDER_MODEL
        ) if requested_model else None
        all_model_options = list(MODEL_ALIASES) + sorted(local_models)
        is_missing = False

        if requested_model and requested_model not in all_model_options:
            all_model_options.append(requested_model)
        if resolved_model and local_models and resolved_model not in local_models:
            # Cloud models run on ollama.com and need not be pulled locally
            is_missing = not is_cloud_model(resolved_model)

        # 4. Define field metadata schema
        agent_fields = [
            {'key': 'name', 'label': 'Agent name', 'type': 'text'},
            # Typing is allowed, e.g. for a cloud model ("gpt-oss:120b-cloud")
            {'key': 'model', 'label': 'Ollama model', 'type': 'select', 'options': all_model_options,
             'new_value_mode': 'add-unique'},
            {
                'key': 'max_tool_turns',
                'label': 'Max Tool Turns',
                'type': 'number',
                'min': 0,
                'max': 50,
                'step': 1
            },
            {
                'key': 'tools',
                'label': 'Tools',
                'type': 'select',
                'multiple': True,
                'options': available_tools,
                'picker': picker.open,
                'picker_icon': 'handyman',
                'picker_tooltip': 'Choose tools with explanations',
            },
            {
                'key': 'skills',
                'label': 'Skills',
                'type': 'select',
                'multiple': True,
                'options': available_skills,
                'picker': skill_picker.open,
                'picker_icon': 'extension',
                'picker_tooltip': 'Choose skills with explanations',
            },
            {
                # auto: by the model's family (thinking_history.py); the
                # telemetry of a turn says what it came to
                'key': 'include_thinking_history',
                'label': 'Thinking of earlier turns',
                'type': 'select',
                'options': {'auto': 'auto (by model)', 'true': 'kept', 'false': 'left out'},
                'booleans': True,
            },
            {
                'key': 'preload_skills',
                'label': 'Preload skills',
                'type': 'checkbox',
            },
            # `session:` (an agent's own conversation, e.g. Trico's) has no
            # field: rarely needed, typed in the text below where it is
        ]

        used_in = await flows_of(self.api_client, "agents", agent_id)
        # What the agent costs before the first question: a chip in the
        # header, kept current while editing; details and Measure on a click
        self._context_panel = ContextCostPanel(self.api_client, tool_infos, skill_infos,
                                               text_of=lambda: self.card.get_full_content())
        # 5. Build UI inside container
        with self.container:
            self.render_header(filename, used_in, md_content)
            self._notes = None
            if notes:
                self._notes = ui.label(" ".join(notes)).classes(
                    "w-full text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-md p-2 mb-2"
                )
            if is_cloud_model(resolved_model):
                with ui.row().classes(
                    "w-full items-center gap-2 p-2 mb-2 rounded-md bg-sky-50 border border-sky-200 no-wrap"
                ):
                    ui.icon("cloud").classes("text-sky-700 text-lg")
                    ui.label(
                        f"Cloud model: prompts to this agent are processed on ollama.com. "
                        f"The project must allow it ({CLOUD_SETTING}=true in its .env)."
                    ).classes("text-xs text-sky-900")

            # Measured options still commented out for the agent's model:
            # the comments only help if someone sees them
            measured = measured_options.agent_note(md_content, resolved_model or "")
            if measured:
                with ui.row().classes(
                    "w-full items-center gap-2 p-2 mb-2 rounded-md bg-slate-50 border border-slate-200 no-wrap"
                ):
                    ui.icon("tune").classes("text-slate-600 text-lg")
                    ui.label(measured).classes("text-xs text-slate-700")

            self._preload_hint = None  # a label of an earlier render is gone
            self.card = self.card_cls(
                fields=agent_fields,
                initial_content=md_content,
                on_change=self._update_preload_hint,
            )
            self.card.inputs['preload_skills'].tooltip(
                "Put the instructions of the listed skills into the system prompt, so the agent "
                "need not load them. For special agents with a few skills; costs tokens in every call."
            )
            self._preload_hint = ui.label("").classes("text-xs text-amber-700")
            self._update_preload_hint(md_content)

            if is_missing and resolved_model:
                self.card.set_field_error('model', f"Model '{resolved_model}' is not installed in local Ollama!")
            if requested_model in MODEL_ALIASES:
                self.card.inputs['model'].tooltip(
                    f"'{requested_model}' = {resolved_model} (VAF_DEFAULT_"
                    f"{'VISION_' if requested_model != 'default' else ''}MODEL in ~/VisualAgentForge/.env)"
                )
