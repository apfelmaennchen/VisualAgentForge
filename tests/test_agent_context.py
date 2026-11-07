"""What an agent fills before the first question: the inspector's
estimate from text length, and the count by the agent's model (three
calls with one output token: prompt, + skills, + tools). Ollama is
replaced by a counter that charges like a verbose chat template."""

import json

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from flow_helpers import make_project
from visual_agent_forge.backend.api.v1.endpoints import agents as agents_endpoint
from visual_agent_forge.backend.core.project_loader import get_current_project
from visual_agent_forge.backend.forge.tools.reference import all_tool_infos
from visual_agent_forge.backend.services import agent_context
from visual_agent_forge.config import settings
from visual_agent_forge.frontend.components.agent_context_panel import estimate, of_context
from visual_agent_forge.schemas.skills import SkillSummary

AGENT = """---
name: helper
model: gemma4:12b
tools: [websearch, calculator, knowledge_search]
skills: [notes]
options:
  num_ctx: 16384
---
You help with notes. {{ formatted_skills }}
"""


class Counter:
    """prompt_eval_count like a model: a token per 4 characters of text, tools
    three times their JSON (a verbose template); remembers the calls."""

    def __init__(self, cached=False):
        self.calls = []
        self.cached = cached

    def chat(self, model, messages, tools=None, stream=False, think=None, options=None):
        self.calls.append({"model": model, "messages": messages, "tools": tools, "options": options, "think": think})
        text = sum(len(m["content"]) for m in messages) // 4
        tool_cost = sum(len(json.dumps(t)) for t in tools or []) * 3 // 4
        if self.cached and tools:
            tool_cost = 5
        return {"prompt_eval_count": text + tool_cost, "eval_count": 1}


@pytest.fixture
def project(tmp_path):
    project = make_project(tmp_path)
    project.ensure_directories()
    notes = project.skills_dir / "notes"
    notes.mkdir(parents=True)
    (notes / "SKILL.md").write_text("---\nname: notes\ndescription: Keep notes tidy and short.\n---\nDo it.\n")
    return project


def test_the_model_counts_prompt_skills_and_tools(project):
    counter = Counter()
    cost = agent_context.measure(project, agent_context.parse(AGENT), client=counter)
    assert len(counter.calls) == 3 and all(c["options"]["num_predict"] == 1 for c in counter.calls)
    assert counter.calls[0]["options"]["num_ctx"] == 16384 and counter.calls[0]["think"] is False
    # Each call opens with its own marker: nothing for Ollama to take from its cache
    markers = {c["messages"][0]["content"].split("\n", 1)[0] for c in counter.calls}
    assert len(markers) == 3
    assert "Keep notes tidy" not in counter.calls[0]["messages"][0]["content"]
    assert "Keep notes tidy" in counter.calls[1]["messages"][0]["content"] and counter.calls[2]["tools"]
    assert cost.tool_count == 3 and cost.skills > 0 and cost.prompt > 0
    assert cost.total == cost.prompt + cost.skills + cost.tools
    assert cost.tools > sum(i.prompt_tokens for i in all_tool_infos() if i.name in
                            ("websearch", "calculator", "knowledge_search"))  # more than the text suggests
    assert sum(p.tokens for p in cost.per_tool) == pytest.approx(cost.tools, abs=2)
    assert cost.per_tool[0].tokens >= cost.per_tool[-1].tokens and cost.note is None


def test_doubts_are_said(project):
    cached = agent_context.measure(project, agent_context.parse(AGENT), client=Counter(cached=True))
    assert "cached" in cached.note
    small = AGENT.replace("num_ctx: 16384", "num_ctx: 100")
    assert "does not fit" in agent_context.measure(project, agent_context.parse(small), client=Counter()).note


def test_the_endpoint_measures_the_unsaved_text_and_explains_failures(project, monkeypatch):
    import ollama

    app = FastAPI()
    app.include_router(agents_endpoint.router, prefix="/agents")
    app.dependency_overrides[get_current_project] = lambda: project
    api = TestClient(app)
    monkeypatch.setattr(ollama, "Client", lambda host=None: Counter())
    answer = api.post("/agents/context", json={"content": AGENT})
    assert answer.status_code == 200 and answer.json()["tool_count"] == 3
    assert api.post("/agents/context", json={"content": "no frontmatter"}).status_code == 422

    class Missing(Counter):
        def chat(self, model, **kwargs):
            raise ollama.ResponseError("model 'gemma4:12b' not found", 404)

    monkeypatch.setattr(ollama, "Client", lambda host=None: Missing())
    failed = api.post("/agents/context", json={"content": AGENT})
    assert failed.status_code == 502 and "pull it" in failed.json()["detail"]
    cloud = api.post("/agents/context", json={"content": AGENT.replace("gemma4:12b", "gemma4:31b-cloud")})
    assert cloud.status_code == 403 and "ALLOW_CLOUD_MODELS" in cloud.json()["detail"]


def test_the_inspector_estimates_while_the_file_is_edited():
    tools = all_tool_infos()
    skills = [SkillSummary(name="notes", file_path="notes/SKILL.md", description="Keep notes tidy and short.")]
    parts = estimate(AGENT, tools, skills)
    assert parts["tool_count"] == 3 and parts["num_ctx"] == 16384 and parts["skills"] > 0
    assert parts["tools"] == sum(t.prompt_tokens for t in tools if t.name in ("websearch", "calculator", "knowledge_search"))
    everything = estimate(AGENT.replace("[websearch, calculator, knowledge_search]", '["*"]'), tools, skills)
    assert everything["tool_count"] == len(tools) and everything["tools"] > parts["tools"]
    assert estimate("no agent", tools, skills) is None
    assert estimate(AGENT.replace("num_ctx: 16384", "num_ctx: default"), tools, skills)["num_ctx"] == settings.DEFAULT_CONTEXT
    assert of_context(4000, 16000) == "4,000 tokens of 16,000 (25%)" and "Ollama's default" in of_context(4000, None)
    assert settings.TEMPLATES_DIR.is_dir()


def test_preloaded_skills_count_their_whole_instructions():
    """vaf_builder preloads five skills: the estimate counted their
    summaries (353 tokens), the model measured 8,051."""
    skills = [SkillSummary(name="notes", file_path="notes/SKILL.md", description="Keep notes tidy.",
                           instructions_tokens=2000)]
    summary_only = estimate(AGENT, [], skills)["skills"]
    preloaded = estimate(AGENT.replace("skills: [notes]", "skills: [notes]\npreload_skills: true"), [], skills)
    assert summary_only < 50 and preloaded["skills"] == 2000
    # Never with '*': the agent factory ignores preload_skills then
    star = AGENT.replace("skills: [notes]", "skills: ['*']\npreload_skills: true")
    assert estimate(star, [], skills)["skills"] < 50
