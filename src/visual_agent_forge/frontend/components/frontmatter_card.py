import re
from io import StringIO
from ruamel.yaml import YAML
from ruamel.yaml.scalarstring import DoubleQuotedScalarString
from nicegui import ui
from typing import Optional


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

        self.yaml = YAML(typ='rt')
        self.yaml.preserve_quotes = True
        self.yaml.compact(seq_seq=False, seq_map=False)
        self.yaml.indent(mapping=2, sequence=4, offset=2)
        self.yaml.whitespace_after_sequence_item = True

        self.current_yaml_data = None
        self.markdown_body = ""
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
                            on_change=lambda e, k=key: self._handle_select_change(k, e.value)
                        ).classes('w-64' if is_multiple else 'w-48')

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

    def _parse_raw(self, full_text: str):
        normalized_text = (full_text or "").replace('\r\n', '\n').strip()
        pattern = r'^---\s*\n(.*?)\n---\s*\n?(.*)$'
        match = re.search(pattern, normalized_text, re.DOTALL)

        if match:
            yaml_str = match.group(1)
            body = match.group(2)
            try:
                data = self.yaml.load(yaml_str)
                if not isinstance(data, dict):
                    data = self.yaml.load("{}")
                return data, body
            except Exception:
                pass

        return self.yaml.load("{}"), full_text

    def _build_full_text(self) -> str:
        if self.current_yaml_data is None:
            self.current_yaml_data = self.yaml.load("{}")

        stream = StringIO()
        self.yaml.dump(self.current_yaml_data, stream)
        yaml_str = stream.getvalue()

        return f"---\n{yaml_str}---\n{self.markdown_body}"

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
        self._updating = True

        if self.current_yaml_data is None:
            self.current_yaml_data = self.yaml.load("{}")

        field_def = next((f for f in self.fields if f['key'] == key), None)

        if field_def and field_def.get('type') == 'select':
            if isinstance(value, list):
                clean_ui_val = [str(v) for v in value]
                yaml_val = [DoubleQuotedScalarString(v) for v in clean_ui_val]
            else:
                clean_ui_val = str(value) if value is not None else None
                yaml_val = DoubleQuotedScalarString(clean_ui_val) if clean_ui_val is not None else None

            self.inputs[key].value = clean_ui_val
            self.current_yaml_data[key] = yaml_val
        else:
            self.current_yaml_data[key] = value

        full_content = self._build_full_text()
        self.full_editor.value = full_content
        self._trigger_on_change()

        self._updating = False

    def _update_from_editor(self, full_text: str):
        if self._updating:
            return
        self._updating = True

        data, body = self._parse_raw(full_text)
        self.current_yaml_data = data if data is not None else self.yaml.load("{}")
        self.markdown_body = body

        self._sync_to_form()
        self._trigger_on_change()

        self._updating = False

    def _trigger_on_change(self):
        if self.on_change_callback:
            self.on_change_callback(self.get_full_content())

    def set_content(self, content: str):
        self._updating = True
        normalized = (content or "").replace('\r\n', '\n')
        data, body = self._parse_raw(normalized)

        self.current_yaml_data = data if data is not None else self.yaml.load("{}")
        self.markdown_body = body
        self.full_editor.value = normalized

        self._sync_to_form()
        self._updating = False

    def get_full_content(self) -> str:
        return self.full_editor.value