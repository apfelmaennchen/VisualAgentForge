"""
Visual Agent Forge - Decision Step Handler
==========================================
Answers questions about a state with probabilities: Ollama's System One
endpoint (/v1/systemone, Ollama v0.35 or later, a System One model such as
`nimble`). One call scores every question; nothing is generated, and its
answers are the model's own probabilities, not text a model wrote about
them.

Three kinds of question (the flow file's names; System One calls yes_no
'noul'), and the result per question:

- choice: {"choice": "billing", "probability": 0.94, "confidence": 0.83,
           "probabilities": {"billing": 0.94, "support": 0.06, ...}}
- yes_no: {"yes": true, "probability": 0.96, "confidence": 0.76}
  (probability of yes; System One gives no confidence here: VAF computes
  it the way System One does for the others, see confidence_of)
- score:  {"score": 0.93, "level": "annoyed", "confidence": 0.82,
           "probabilities": {"angry": 0.07, "annoyed": 0.93, ...}}
  (the level nearest to the score; probabilities by level, not by number)

A condition step then routes on it, and can ask how sure it is:
`steps.triage.team.choice == 'billing' and steps.triage.team.confidence > 0.7`.
`probability` is the chosen option's own probability; `confidence` is
stricter, it measures how concentrated all probabilities are (0.94 for
billing gave a confidence of 0.83). Neither says whether the answer is
right.

License:        SPDX-License-Identifier: AGPL-3.0-or-later
Author:         Stefan Förster (apfelmaennchen) <sof@gmx.de>
"""

from __future__ import annotations

import asyncio
import json
import math
import time
from typing import Any

import ollama

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge.backend.services.flows.input_resolver_service import InputResolverService
from visual_agent_forge.backend.services.db_services import record_step_turn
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
        return {"yes": probability >= 0.5, "probability": round(probability, 4),
                "confidence": round(confidence_of([probability, 1.0 - probability]), 4)}
    probabilities = {str(k): round(float(v), 4) for k, v in (get("probabilities") or {}).items()}
    confidence = round(float(get("confidence", 0.0)), 4)
    if question.type == "choice":
        choice = get("choice")
        return {"choice": choice, "probability": probabilities.get(str(choice), 0.0), "confidence": confidence,
                "probabilities": probabilities}
    score = float(get("score", 0.0))
    levels = list(question.criteria or [])
    level = levels[min(max(round(score), 0), len(levels) - 1)] if levels else None
    return {"score": round(score, 3), "level": level, "confidence": confidence,
            "probabilities": by_level(probabilities, levels)}


def confidence_of(probabilities: list[float]) -> float:
    """1 - the entropy of the probabilities, divided by its maximum: 1 when
    one answer has everything, 0 when all are equally likely. This is what
    System One reports as confidence for choice and score (checked against
    its answers: 0.8346 for 0.94/0.06/0.0002/0.0004); for yes_no it reports
    none, so the same measure is computed here (0.96 -> 0.76, 0.59 -> 0.02)."""
    values = [p for p in probabilities if p > 0]
    if len(probabilities) < 2:
        return 1.0
    entropy = -sum(p * math.log(p) for p in values)
    return max(0.0, 1.0 - entropy / math.log(len(probabilities)))


def by_level(probabilities: dict[str, float], levels: list[str]) -> dict[str, float]:
    """System One numbers a score's levels ('0', '1', ...): named by their
    descriptions, as the flow file wrote them. Numbers stay where a name
    would be ambiguous (two levels described alike) or is unknown."""
    if len(set(levels)) != len(levels):
        return probabilities
    named = {}
    for key, value in probabilities.items():
        index = int(key) if key.isdigit() else -1
        named[levels[index] if 0 <= index < len(levels) else key] = value
    return named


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
        result = {name: result_of(question, answers[name]) for name, question in (step.questions or {}).items()}
        if context.project.db_path:
            # In the session like a tool or script step: what was asked, of which model, and the answers
            asked = {"model": model, "state": state, "questions": questions}
            await asyncio.to_thread(record_step_turn, context.project.db_path, context.session_id, "decision",
                                    step.id, asked, json.dumps(result, ensure_ascii=False))
        return result
