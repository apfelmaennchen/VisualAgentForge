"""
Visual Agent Forge - Decision Step Handler
==========================================
Answers questions about a state with probabilities: Ollama's System One
endpoint (/v1/systemone, Ollama v0.35 or later, a System One model such as
`nimble`). One call scores every question; nothing is generated, so it is
fast and its answers are the model's own probabilities, not text a model
wrote about them.

Three kinds of question (the flow file's names; System One calls yes_no
'noul'), and the result per question:

- choice: {"choice": "billing", "confidence": 0.93, "probabilities": {...}}
- yes_no: {"yes": true, "probability": 0.87}  (probability of yes)
- score:  {"score": 2.4, "level": "<the description it is closest to>",
           "confidence": 0.71, "probabilities": {...}}

A condition step then routes on it, and can ask how sure it is:
`steps.triage.team.choice == 'billing' and steps.triage.team.confidence > 0.7`.
Confidence measures how concentrated the probabilities are, not whether
the answer is right.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import time
from typing import Any

import ollama

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService
from visual_agent_forge.backend.services.flows.step_handlers.base import BaseStepHandler, FlowExecutionContext
from visual_agent_forge.config import settings
from visual_agent_forge.schemas.flows import DecisionQuestion, FlowStep

REQUIREMENTS = "Decision steps need Ollama v0.35 or later and a System One model"


def _content(value: Any) -> Any:
    """System One takes text, a JSON object or array."""
    return value if isinstance(value, (str, dict, list)) else ("" if value is None else str(value))


def request_question(question: DecisionQuestion, instructions: Any) -> dict[str, Any]:
    """The question as System One takes it."""
    body: dict[str, Any] = {"instructions": _content(instructions)}
    if question.type == "choice":
        body.update(type="choice", criteria=dict(question.criteria or {}))
    elif question.type == "score":
        body.update(type="score", criteria=list(question.criteria or []))
    else:
        body["type"] = "noul"
        if question.criteria:
            # Both descriptions or none: name the missing one plainly
            criteria = dict(question.criteria)
            body["criteria"] = {"true": criteria.get("yes") or "yes", "false": criteria.get("no") or "no"}
    return body


def result_of(question: DecisionQuestion, answer: Any) -> dict[str, Any]:
    """A System One answer as the step result shows it (see the module doc)."""
    get = answer.get if isinstance(answer, dict) else lambda key, default=None: getattr(answer, key, default)
    if question.type == "yes_no":
        probability = float(get("noul", 0.0))
        return {"yes": probability >= 0.5, "probability": round(probability, 4)}
    probabilities = {str(k): round(float(v), 4) for k, v in (get("probabilities") or {}).items()}
    confidence = round(float(get("confidence", 0.0)), 4)
    if question.type == "choice":
        return {"choice": get("choice"), "confidence": confidence, "probabilities": probabilities}
    score = float(get("score", 0.0))
    levels = list(question.criteria or [])
    level = levels[min(max(round(score), 0), len(levels) - 1)] if levels else None
    return {"score": round(score, 3), "level": level, "confidence": confidence, "probabilities": probabilities}


def explain(error: Exception, model: str) -> str:
    text = str(getattr(error, "error", None) or error)
    status = getattr(error, "status_code", None)
    if status == 404 and "model" in text.lower():
        return f"the model '{model}' is not there: `ollama pull {model}` (or set VAF_DECISION_MODEL / 'model:')"
    if status == 404:
        return f"Ollama has no /v1/systemone: {REQUIREMENTS} ({text})"
    return f"{text} ({REQUIREMENTS}; model '{model}')"


class DecisionStepHandler(BaseStepHandler):
    def __init__(self, input_resolver: InputResolverService | None = None) -> None:
        self.input_resolver = input_resolver or InputResolverService()

    async def execute(
        self,
        step: FlowStep,
        step_index: int,
        context: FlowExecutionContext,
        resolved_inputs: dict[str, Any],
    ) -> Any:
        resolver = self.input_resolver
        jinja = resolver.build_context(context.scope_results, {**context.scope_inputs, **resolved_inputs})
        state = _content(resolver.resolve_value(step.state, jinja, "state"))
        questions = {
            name: request_question(question, resolver.resolve_value(question.instructions, jinja,
                                                                    f"questions.{name}.instructions"))
            for name, question in (step.questions or {}).items()
        }
        model = step.model or settings.DECISION_MODEL
        started = time.monotonic()
        try:
            response = await asyncio.to_thread(ollama.systemone, model=model, state=state, questions=questions)
        except (ollama.ResponseError, ollama.RequestError, ConnectionError) as err:
            raise RuntimeError(f"Decision step '{step.id}': {explain(err, model)}") from err
        answers = response.answers if hasattr(response, "answers") else response["answers"]
        missing = [name for name in questions if name not in answers]
        if missing:
            raise RuntimeError(f"Decision step '{step.id}': no answer for {', '.join(missing)} from '{model}'.")
        logger.info(f"Flow: decision '{step.id}' with {model}: {len(questions)} question(s) "
                    f"in {time.monotonic() - started:.1f} s.")
        return {name: result_of(question, answers[name]) for name, question in (step.questions or {}).items()}
