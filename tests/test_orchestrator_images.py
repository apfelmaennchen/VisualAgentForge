"""Images given to a job reach the model (e.g. run_sub_agent -> image_analyzer)."""

from types import SimpleNamespace

from visual_agent_forge.backend.forge.ollama_agent.history_to_ollama_messages import (
    history_to_ollama_messages,
)
from visual_agent_forge.backend.forge.ollama_agent.react_orchestrator import ReActOrchestrator


def test_converter_keeps_images_of_plain_messages():
    messages = [{"role": "user", "content": "Describe", "images": ["/w/s/scan.png"]}]
    assert history_to_ollama_messages(messages) == [
        {"role": "user", "content": "Describe", "images": ["/w/s/scan.png"]}
    ]
    assert "images" not in history_to_ollama_messages([{"role": "user", "content": "Hi"}])[0]


class FakeClient:
    def __init__(self):
        self.calls = []

    def chat(self, **kwargs):
        self.calls.append(kwargs)
        return iter([{"message": {"content": "A receipt."}, "done": True, "done_reason": "stop"}])


def test_orchestrator_sends_the_image_to_ollama(tmp_path):
    image = tmp_path / "test-ocr-image.png"
    image.write_bytes(b"\x89PNG fake")
    orchestrator = ReActOrchestrator(model="vision-model", system_instructions="Look.", max_tool_turns=1)
    orchestrator.client = FakeClient()

    stream = orchestrator.run_turn_stream(
        turn_index=0,
        messages=[{"role": "user", "content": "Describe the image", "images": [str(image)]}],
        return_mode="sanitized",
    )
    for _ in stream:
        pass

    sent = orchestrator.client.calls[0]["messages"]
    user = next(m for m in sent if m["role"] == "user")
    assert user["images"] == [str(image)]
