"""Views open where the user left them, per project and browser."""

from visual_agent_forge.frontend.components.view_memory import recall, remember


def test_per_view_and_project():
    storage: dict = {}
    assert recall("workbench", "p1", storage) is None
    remember("workbench", "p1", "offer-miller", storage)
    remember("workbench", "p2", "session-2", storage)
    remember("flows", "p1", {"flow_id": "report", "execution_id": "r1"}, storage)
    remember("workbench", "p1", "", storage)  # nothing to remember
    assert recall("workbench", "p1", storage) == "offer-miller"
    assert recall("workbench", "p2", storage) == "session-2"
    assert recall("flows", "p1", storage) == {"flow_id": "report", "execution_id": "r1"}
    assert recall("flows", "p2", storage) is None


def test_outside_a_page_nothing_is_stored():
    remember("workbench", "p1", "x")  # no user storage in tests: no error
    assert recall("workbench", "p1") is None
