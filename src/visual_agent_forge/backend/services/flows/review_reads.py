"""
Visual Agent Forge - Steps after a review that read the unedited version
========================================================================
A review lets a person correct a value (a field's `default` shows it,
`{{ steps.listing.text }}`); every step after it must read the field the
person edited (`{{ steps.review.tasks }}`), not the value it showed. A
verifier or report given the plan from before the review checks a plan
nobody approved, and the run looks right. The skill flow_authoring says
so; builders still wrote it, and the trial cannot see it (samples answer
the review unchanged).

Reported: a step after the review (later in the flow) that reads what a
form field showed (`steps.listing.text`) or what script steps made it
from (`steps.plan.tasks`; a script that formats the plan for the review
is the usual way), or a part of it, and not the review itself. A step
that reads both (a comparison of before and after) is meant; another
field of the step and the whole step around a shown field are not
reported (the templates' reports and `mark_answered` read those), nor a
step that reads a result made from the review: a step reading it, or a
condition or loop around such a step (Bibliography's report reads what
the deletion after its review did). Whether
the old version is still needed the check cannot see, so it is a warning.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterator

from visual_agent_forge.schemas.flows import FlowConfig, FlowProblem, FlowStep

# steps.x, steps.x.field, steps.x.field.sub: the part of a result read
_STEP_REF = re.compile(r"\bsteps\.(\w+(?:\.\w+)*)")
_NESTED = ("steps", "then_steps", "else_steps")


def _walk(steps: list[FlowStep], path: tuple[int | str, ...] = ()) -> Iterator[tuple[FlowStep, tuple[int | str, ...]]]:
    """Every step in the order of the file (a loop's or branch's steps
    right after it)."""
    for index, step in enumerate(steps):
        here = path + (index,)
        yield step, here
        for name in _NESTED:
            nested = getattr(step, name, None)
            if isinstance(nested, list):
                yield from _walk(nested, here + (name,))


def _own_refs(step: FlowStep) -> set[str]:
    """What this step itself reads, as `x` or `x.field` (not its loop's or
    branch's steps, which are checked on their own)."""
    data = step.model_dump(mode="json", exclude={"form", *_NESTED})
    return set(_STEP_REF.findall(json.dumps(data, ensure_ascii=False)))


def _shown(review: FlowStep) -> dict[str, str]:
    """What each editable form field shows: field name -> `x` or `x.field`."""
    shown: dict[str, str] = {}
    for form_field in review.form or []:
        refs = set(_STEP_REF.findall(json.dumps(form_field.default, ensure_ascii=False)))
        if len(refs) == 1:
            shown[form_field.name] = refs.pop()
    return shown


def _made_from(shown: str, by_id: dict[str, FlowStep]) -> set[str]:
    """What the field shows and what it was made from by script steps (a
    script that formats a list for the review): reading those is reading
    the unedited version too."""
    sources = {shown}
    todo = [shown]
    while todo:
        step = by_id.get(todo.pop().split(".")[0])
        if step is None or step.type.value != "script":
            continue
        for ref in _own_refs(step):
            if ref not in sources and ref.split(".")[0] in by_id:
                sources.add(ref)
                todo.append(ref)
    return sources


def _within(read: str, sources: set[str]) -> bool:
    """A read of what a source holds: the same part or a part of it
    (steps.draft.to.0 of steps.draft.to). Another field of the step
    (steps.draft.email_id) or the whole step around a shown field is not
    reported: the check cannot tell which part is used."""
    return any(read == source or read.startswith(source + ".") for source in sources)


def _edited(review: FlowStep, ordered: list[tuple[FlowStep, tuple[int | str, ...]]]) -> set[str]:
    """The review and the steps whose result is made from it: a step that
    reads it (or one of these), and the condition or loop around such a
    step, whose result carries the branch's or the iterations'."""
    by_path = {path: step for step, path in ordered}
    edited = {review.id}
    for step, path in ordered:
        if step.id in edited or not any(ref.split(".")[0] in edited for ref in _own_refs(step)):
            continue
        edited.add(step.id)
        for end in range(len(path) - 1, 0, -1):
            if path[end] in _NESTED and path[:end] in by_path:
                edited.add(by_path[path[:end]].id)
    return edited


def problems(flow: FlowConfig) -> list[FlowProblem]:
    ordered = list(_walk(flow.steps))
    by_id = {step.id: step for step, _ in ordered}
    found: list[FlowProblem] = []
    for position, (review, _path) in enumerate(ordered):
        if review.type.value != "hitl" or not review.form:
            continue
        edited = _edited(review, ordered)
        for field_name, shown in _shown(review).items():
            unedited = _made_from(shown, by_id)
            for later, later_path in ordered[position + 1:]:
                refs = _own_refs(later)
                if any(ref.split(".")[0] in edited for ref in refs):
                    continue  # reads the edited version (perhaps beside the old one)
                old = sorted(ref for ref in refs if _within(ref, unedited))
                if not old:
                    continue
                found.append(FlowProblem(
                    severity="warning", step_id=later.id, step_path=list(later_path),
                    message=(f"Step '{later.id}' comes after review '{review.id}' but reads "
                             f"{', '.join(f'steps.{ref}' for ref in old)}, the version before the review "
                             f"(its field '{field_name}' shows it): what the person corrects does not reach "
                             f"this step. Read {{{{ steps.{review.id}.{field_name} }}}} instead (a script turns "
                             "it back into data), or say why it needs the old one."),
                ))
    return found
