import re
from io import StringIO
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from nicegui import ui
from typing import Any, Optional

# "---\n<yaml>---\n<body>"; the YAML part keeps its trailing newline and the
# body is taken verbatim, so an unchanged document is written back byte-exact.
_FRONTMATTER = re.compile(r"^---[ \t]*\n(.*?\n)?---[ \t]*(?:\n|$)(.*)$", re.DOTALL)


def make_round_trip_yaml() -> YAML:
    """ruamel.yaml configured to reproduce frontmatter files unchanged:
    comments, quoting, key order, `- key: value` list items and long lines
    (no re-wrapping) survive a load/dump cycle."""
    yaml = YAML(typ="rt")
    yaml.preserve_quotes = True
    # seq_map=True keeps "- id: x" on one line (False would emit "-\n  id: x")
    yaml.compact(seq_seq=False, seq_map=True)
    yaml.indent(mapping=2, sequence=4, offset=2)
    yaml.whitespace_after_sequence_item = True
    yaml.width = 4096  # never re-wrap long values
    return yaml


def split_frontmatter(text: str) -> tuple[str, str] | None:
    """Splits a document into (yaml_text, body). Returns None if the text has
    no frontmatter block. Only CRLF line endings are normalized."""
    normalized = (text or "").replace("\r\n", "\n")
    match = _FRONTMATTER.match(normalized.lstrip("\ufeff"))
    if not match:
        return None
    return match.group(1) or "", match.group(2)


def join_frontmatter(yaml_text: str, body: str) -> str:
    if yaml_text and not yaml_text.endswith("\n"):
        yaml_text += "\n"
    return f"---\n{yaml_text}---\n{body}"


def dump_yaml(yaml: YAML, data: Any) -> str:
    stream = StringIO()
    yaml.dump(data, stream)
    return stream.getvalue()


class FlexibleFrontmatterCard(ui.card):
    """
    Universal Frontmatter Editor Component for NiceGUI.

    Dynamically renders UI controls (inputs, dropdowns, checkboxes, multi-selects)
    for standard frontmatter fields while maintaining a fully synchronized CodeMirror editor.
    """

    def __init__(self, fields: list, initial_content: str = "", on_change=None, **kwargs):
        super().__init__(**kwargs)
        self.classes('w-full p-4 bg-white border border-slate-200 rounded-lg shadow-none')

        self.fields = fields
        self.on_change_callback = on_change

        # Imported here: frontmatter_document imports the helpers of this module
        from visual_agent_forge.frontend.components.frontmatter_document import (
            FrontmatterDocument,
        )

        self.doc = FrontmatterDocument()
        self.yaml = self.doc.yaml
        # False while the editor text cannot be parsed: form edits would
        # otherwise overwrite the user's text with the last valid state.
        self._doc_valid = True
        self.inputs = {}
        self._updating = False

        self._build_ui()
        if initial_content:
            self.set_content(initial_content)

    def _handle_select_change(self, key: str, new_val):
        """Applies selection logic (e.g., mutually exclusive wildcard selection)."""
        field_def = next((f for f in self.fields if f['key'] == key), None)

        if field_def and field_def.get('type') == 'select' and field_def.get('multiple', False):
            if isinstance(new_val, list):
                clean_new = [str(x) for x in new_val]

                # Use current internal YAML state as ground truth before form update
                current_raw = self.current_yaml_data.get(key, []) if self.current_yaml_data else []
                if isinstance(current_raw, list):
                    clean_old = [str(x) for x in current_raw]
                else:
                    clean_old = [str(current_raw)] if current_raw else []

                # Case 1: '*' was just added -> Keep ONLY '*'
                if "*" in clean_new and "*" not in clean_old:
                    new_val = ["*"]

                # Case 2: Specific skill added while '*' was active -> Remove '*'
                elif "*" in clean_new and len(clean_new) > 1 and "*" in clean_old:
                    new_val = [item for item in clean_new if item != "*"]

        self._update_from_form(key, new_val)

    def _build_ui(self):
        with self:
            with ui.row().classes('w-full items-center gap-4 flex-wrap mb-2'):
                for field in self.fields:
                    key = field['key']
                    label = field.get('label', key)
                    f_type = field.get('type', 'text')

                    if f_type == 'text':
                        self.inputs[key] = ui.input(
                            label,
                            on_change=lambda e, k=key: self._update_from_form(k, e.value)
                        ).classes('flex-1 min-w-[200px]')

                    elif f_type == 'number':
                        self.inputs[key] = ui.number(
                            label,
                            value=field.get('default', None),
                            min=field.get('min'),
                            max=field.get('max'),
                            step=field.get('step', 1),
                            on_change=lambda e, k=key: self._update_from_form(k,
                                                                              int(e.value) if e.value is not None else None)
                        ).classes('w-32')

                    elif f_type == 'select':
                        is_multiple = field.get('multiple', False)
                        self.inputs[key] = ui.select(
                            field.get('options', []),
                            label=label,
                            multiple=is_multiple,
                            # 'add-unique' turns the select into a free tag input
                            new_value_mode=field.get('new_value_mode'),
                            on_change=lambda e, k=key: self._handle_select_change(k, e.value)
                        ).classes('w-64' if is_multiple else 'w-48')
                        picker = field.get('picker')
                        if picker is not None:
                            # A dialog that explains the options and picks them
                            # (e.g. the tool picker): picker(current) -> new value or None
                            with self.inputs[key].add_slot('append'):
                                ui.button(icon=field.get('picker_icon', 'help_outline')).props(
                                    'flat round dense size=sm color=primary'
                                ).tooltip(field.get('picker_tooltip', 'Explain and choose')).on(
                                    'click.stop', lambda k=key, p=picker: self._open_picker(k, p)
                                )

                    elif f_type == 'checkbox':
                        self.inputs[key] = ui.checkbox(
                            label,
                            on_change=lambda e, k=key: self._update_from_form(k, e.value)
                        )

            self.full_editor = ui.codemirror(
                "",
                language='Markdown',
                line_wrapping=False,
                on_change=lambda e: self._update_from_editor(e.value)
            ).classes('h-[calc(100vh-410px)] w-full border border-slate-200 rounded-md shadow-none')

    async def _open_picker(self, key: str, picker) -> None:
        current = self.inputs[key].value
        chosen = await picker(list(current) if isinstance(current, list) else current)
        if chosen is not None:
            self._update_from_form(key, chosen)

    def set_field_options(self, key: str, options: list):
        """Dynamically updates the available options for a select input."""
        if key in self.inputs and hasattr(self.inputs[key], 'options'):
            self.inputs[key].options = options
            self.inputs[key].update()

    def set_field_error(self, key: str, error_msg: Optional[str] = None):
        """Sets or clears a red error highlight and error message on an input component."""
        if key in self.inputs:
            comp = self.inputs[key]
            if hasattr(comp, 'props'):
                if error_msg:
                    comp.props(f'error error-message="{error_msg}"')
                else:
                    comp.props(remove='error error-message')
                comp.update()

    @property
    def current_yaml_data(self):
        return self.doc.data

    @property
    def markdown_body(self) -> str:
        return self.doc.body

    def _build_full_text(self) -> str:
        return self.doc.text

    def _sync_to_form(self):
        """Updates GUI input components to reflect current internal YAML data."""
        if self.current_yaml_data is None:
            return

        for field in self.fields:
            key = field['key']
            if key in self.inputs:
                val = self.current_yaml_data.get(key, None)
                f_type = field.get('type')

                if f_type == 'checkbox':
                    self.inputs[key].value = bool(val)
                elif f_type == 'number':
                    self.inputs[key].value = int(val) if val is not None else None
                elif f_type == 'select' and field.get('multiple', False):
                    if isinstance(val, list):
                        self.inputs[key].value = [str(item) for item in val if item is not None]
                    elif val is not None:
                        self.inputs[key].value = [str(val)]
                    else:
                        self.inputs[key].value = []
                elif f_type == 'select':
                    self.inputs[key].value = str(val) if val is not None else None
                else:
                    self.inputs[key].value = str(val) if val is not None else ''

    def _update_from_form(self, key: str, value):
        if self._updating:
            return
        if not self._doc_valid:
            ui.notify("Fix the YAML in the editor first", color="warning")
            self._updating = True  # resetting the field must not re-enter here
            self._sync_to_form()
            self._updating = False
            return
        self._updating = True

        field_def = next((f for f in self.fields if f['key'] == key), None)

        if field_def and field_def.get('type') == 'select':
            if isinstance(value, list):
                clean_ui_val = [str(v) for v in value]
                yaml_val = [DoubleQuotedScalarString(v) for v in clean_ui_val]
            else:
                clean_ui_val = str(value) if value is not None else None
                yaml_val = DoubleQuotedScalarString(clean_ui_val) if clean_ui_val is not None else None

            self.inputs[key].value = clean_ui_val
            self.doc.set([key], yaml_val)
        else:
            self.doc.set([key], value)

        full_content = self._build_full_text()
        self.full_editor.value = full_content
        self._trigger_on_change()

        self._updating = False

    def _update_from_editor(self, full_text: str):
        if self._updating:
            return
        self._updating = True

        try:
            self.doc.set_text(full_text)
            self._doc_valid = True
        except ValueError:
            # Keep the last valid state while the user is still typing
            self._doc_valid = False
            self._updating = False
            return

        self._sync_to_form()
        self._trigger_on_change()

        self._updating = False

    def _trigger_on_change(self):
        if self.on_change_callback:
            self.on_change_callback(self.get_full_content())

    def set_content(self, content: str):
        self._updating = True
        normalized = (content or "").replace('\r\n', '\n')
        try:
            self.doc.set_text(normalized)
            self._doc_valid = True
        except ValueError:
            self.doc.set_text("")
            self._doc_valid = False
        self.full_editor.value = normalized

        self._sync_to_form()
        self._updating = False

    def get_full_content(self) -> str:
        return self.full_editor.value