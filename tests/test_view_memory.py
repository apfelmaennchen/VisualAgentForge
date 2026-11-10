"""Views open where the user left them, per project and browser."""

from visual_agent_forge.frontend.components.view_memory import forget, recall, remember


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


def test_forget_drops_what_remember_cannot_clear():
    """Unsaved flow edits: the last one saved leaves an empty dict, which
    remember() ignores; forget() drops the entry."""
    storage: dict = {}
    remember("flow_unsaved", "p1", {"minutes": "---\nname: x\n---\n"}, storage)
    remember("flow_unsaved", "p2", {"other": "y"}, storage)
    forget("flow_unsaved", "p1", storage)
    assert recall("flow_unsaved", "p1", storage) is None
    assert recall("flow_unsaved", "p2", storage) == {"other": "y"}
