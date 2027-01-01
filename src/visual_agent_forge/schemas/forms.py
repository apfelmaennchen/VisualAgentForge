"""
Visual Agent Forge - Form Schemas
=================================
The fields of a form (a review step's form, or a flow's declared inputs:
the start form) and how the values a person or a caller gives are checked
and normalised. Shared by the backend and the frontend; moved out of
flows.py by subject.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
from enum import Enum
from typing import Any

from pydantic import BaseModel, Field, field_validator, model_validator


class FormFieldType(str, Enum):
    TEXT = "text"
    TEXTAREA = "textarea"
    NUMBER = "number"
    BOOL = "bool"
    CHOICE = "choice"
    LIST = "list"  # one item per line (or a JSON array); value: list of strings
    # A choice shown as one button per option in a HITL form: the click is
    # the answer and sends the form, so there is no separate Submit
    BUTTONS = "buttons"
    # A file the person uploads or picks from the workbench; the run gets it
    # in its work folder and the value is its name there (flow_files.py)
    FILE = "file"
    # Items to tick, one row each with its label (Markdown: a title as a
    # link, a reason); value: the ticked items' values. A review over a list
    # of candidates: a table above and a list of URLs below to match it
    # against meant searching the list for each row
    CHECKLIST = "checklist"


class FormField(BaseModel):
    """One field of a form: a human-in-the-loop step's form, or a flow's
    declared inputs (the start form)."""

    name: str = Field(..., description="Key of the value in the step result")
    type: FormFieldType = FormFieldType.TEXT
    label: str | None = Field(default=None, description="Shown above the field (default: name)")
    options: list[str] = Field(
        default_factory=list, description="Choices ('choice' and 'buttons' fields only)"
    )
    default: Any = Field(
        default=None,
        description="Pre-filled value; may be a template, e.g. '{{ steps.draft }}' "
        "to let the reviewer edit a draft",
    )
    required: bool = Field(
        default=True, description="Must be filled in ('bool' fields are never empty)"
    )
    description: str | None = Field(default=None, description="Help text shown with the field")
    items: Any = Field(
        default=None,
        description="'checklist' fields only: the items to tick, a list of texts or of {value, label} "
        "(label in Markdown), or a template giving one, e.g. \"{{ steps.rows }}\"; 'default' is the "
        "list of values ticked at first",
    )

    @field_validator("options", mode="before")
    @classmethod
    def yaml_words(cls, value: Any) -> Any:
        """YAML reads `[yes, no]` as true and false and `[1, 2]` as numbers:
        options are meant as the words written (like a decision's criteria)."""
        if isinstance(value, list):
            return [("yes" if item is True else "no" if item is False else
                     str(item) if isinstance(item, (int, float)) else item) for item in value]
        return value

    @model_validator(mode="after")
    def validate_choice(self) -> FormField:
        if self.type in (FormFieldType.CHOICE, FormFieldType.BUTTONS) and not self.options:
            raise ValueError(f"{self.type.value.capitalize()} field '{self.name}' requires 'options'.")
        if self.type is FormFieldType.CHECKLIST and self.items in (None, "", []):
            raise ValueError(f"Checklist field '{self.name}' requires 'items'.")
        return self


def checklist_ticked(value: Any) -> list[str]:
    """The values a checklist's default ticks: a list, or one per line."""
    return [] if _empty(value) else _to_list(value)


def checklist_items(items: Any) -> list[tuple[str, str]]:
    """(value, label) of a checklist's items: a text is both, a mapping
    gives `value` and `label` (the value when it has none). Anything else
    (a template not rendered yet) gives no items."""
    if not isinstance(items, (list, tuple)):
        return []
    out = []
    for item in items:
        if isinstance(item, dict):
            value = str(item.get("value", "")).strip()
            label = str(item.get("label") or value)
        else:
            value = label = str(item).strip()
        if value:
            out.append((value, label))
    return out


# --- Form values (HITL answers and declared flow inputs) ---


def _to_bool(value: Any) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("true", "1", "yes", "on")
    return bool(value)


def _to_list(value: Any) -> list[str]:
    if isinstance(value, (list, tuple)):
        items = [str(v) for v in value]
    else:
        text = str(value).strip()
        if text.startswith("["):
            try:
                parsed = json.loads(text)
            except ValueError:
                parsed = None
            if isinstance(parsed, list):
                return [str(v).strip() for v in parsed if str(v).strip()]
        items = text.splitlines() if "\n" in text else text.split(",")
    return [item.strip() for item in items if item.strip()]


def _empty(value: Any) -> bool:
    return value is None or (isinstance(value, str) and not value.strip()) or value == []


def form_default_text(field_type: str, value: Any) -> Any:
    """A form field's default as the form shows it to the person: a list
    field one item per line, a text field a structured value as indented
    JSON (a review prefilled with a JSON text gets it back, rendered into
    a list, as JSON to edit); other fields and text unchanged. Never cut:
    what the person sends back unchanged is the whole value. The trial of
    *Build a flow* answers a review with the same text."""
    if value is None or isinstance(value, str):
        return value
    if field_type == "list" and isinstance(value, (list, tuple)):
        return "\n".join(str(item) for item in value)
    if field_type in ("list", "text", "textarea"):
        return json.dumps(value, indent=2, ensure_ascii=False, default=str)
    return value


def validate_form_values(
    fields: list[FormField] | list[dict[str, Any]],
    values: dict[str, Any] | None,
    use_defaults: bool = False,
) -> dict[str, Any]:
    """Checks and normalises values against form fields (types, required,
    choices); returns the normalised values or raises ValueError with a
    readable message. Unknown names are rejected, so typos (in an API call
    or a CLI --input) do not go unnoticed. With `use_defaults`, missing
    values take the field's default (flow inputs; a HITL form shows its
    defaults pre-filled instead)."""
    fields = [f if isinstance(f, FormField) else FormField.model_validate(f) for f in fields]
    values = dict(values or {})
    known = {f.name for f in fields}
    unknown = sorted(set(values) - known)
    if unknown:
        raise ValueError(
            f"Unknown field(s): {', '.join(unknown)}. Known: {', '.join(sorted(known)) or '-'}."
        )

    result: dict[str, Any] = {}
    for field in fields:
        label = field.label or field.name
        value = values.get(field.name)
        if _empty(value) and use_defaults and field.default is not None:
            value = field.default
        if field.type is FormFieldType.BOOL:
            result[field.name] = _to_bool(value)
            continue
        if value is None or _empty(value):
            if field.required:
                raise ValueError(f"'{label}' is required.")
            # An empty text is "" as an empty list is []: a step's
            # "{{ inputs.x }}" and a condition's `inputs.x | trim` see empty
            # text, not None (which became "None", a query OpenAlex was sent)
            result[field.name] = ([] if field.type in (FormFieldType.LIST, FormFieldType.CHECKLIST)
                                  else "" if field.type in (FormFieldType.TEXT, FormFieldType.TEXTAREA)
                                  else None)
            continue
        if field.type is FormFieldType.NUMBER:
            try:
                number = float(value)
            except (TypeError, ValueError):
                raise ValueError(f"'{label}' must be a number.") from None
            result[field.name] = int(number) if number.is_integer() else number
        elif field.type in (FormFieldType.CHOICE, FormFieldType.BUTTONS):
            if str(value) not in field.options:
                raise ValueError(f"'{label}' must be one of: {', '.join(field.options)}.")
            result[field.name] = str(value)
        elif field.type is FormFieldType.LIST:
            items = _to_list(value)
            if not items and field.required:
                raise ValueError(f"'{label}' needs at least one item.")
            result[field.name] = items
        elif field.type is FormFieldType.CHECKLIST:
            ticked = _to_list(value)
            allowed = [v for v, _ in checklist_items(field.items)]
            # Only what the form offered: a value from elsewhere (an API
            # call, a typo) would run steps on an item nobody saw
            strange = [v for v in ticked if allowed and v not in allowed]
            if strange:
                raise ValueError(f"'{label}' has values that are not among its items: {', '.join(strange)}.")
            result[field.name] = ticked
        elif isinstance(value, (list, tuple)):
            # A list for a text field: one item per line, as a person types it
            # (str() would give "['a', 'b']", which a template reads back as a list)
            result[field.name] = "\n".join(str(item) for item in value)
        else:
            result[field.name] = value if isinstance(value, str) else str(value)
    return result
