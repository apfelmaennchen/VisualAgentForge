"""
Visual Agent Forge - Knowledge Evaluation File
==============================================
The project's knowledge_eval.yaml: questions whose answer is known, to
measure the knowledge search (`vaf knowledge eval`).

    questions:
      - question: Wie viele Kilo Proben brachte Apollo 11 mit?
        expect: 21,6 kg Gestein
        file: Apollo 11 - Wikipedia.pdf
"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class EvalQuestion(BaseModel):
    model_config = ConfigDict(extra="forbid")

    question: str = Field(..., min_length=1, description="Asked as a person would ask it")
    expect: str | list[str] = Field(
        ...,
        description="A short passage of the answer, as it is in the document: the chunk that contains it "
        "is the right hit (case, spaces and Markdown links do not matter). A few words, so that a chunk border "
        "after a rebuild does not cut it. A list for an answer made of several passages "
        "([Armstrong, Aldrin, Collins]): each is looked for on its own",
    )
    file: str | None = Field(
        default=None, description="The document with the answer: its name or its path in knowledge/"
    )
    alternatives: list[str] = Field(
        default_factory=list, description="Other phrasings searched with it, as an agent passes them"
    )
    note: str | None = Field(default=None, description="Free text, e.g. why the question is hard")

    @field_validator("question")
    @classmethod
    def not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("must not be empty")
        return value.strip()

    @field_validator("expect", mode="before")
    @classmethod
    def expect_pieces(cls, value: object) -> str | list[str]:
        """Text or a list of texts; numbers as written (`expect: 1969`)."""
        items = value if isinstance(value, list) else [value]
        cleaned = ["" if item is None else str(item).strip() for item in items]
        if not cleaned or not all(cleaned):
            raise ValueError("must not be empty")
        return cleaned if isinstance(value, list) else cleaned[0]


class EvalFile(BaseModel):
    model_config = ConfigDict(extra="forbid")

    questions: list[EvalQuestion] = Field(default_factory=list)
