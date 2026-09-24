"""The Workbench opens the last session, per project and browser."""

from visual_agent_forge.frontend.components.chat_ui.session_memory import last_session, remember_session


def test_last_session_per_project():
    storage: dict = {}
    assert last_session("p1", storage) is None
    remember_session("p1", "offer-miller", storage)
    remember_session("p2", "session-2", storage)
    remember_session("p1", "", storage)  # nothing to remember
    assert last_session("p1", storage) == "offer-miller"
    assert last_session("p2", storage) == "session-2"


def test_outside_a_page_nothing_is_stored():
    remember_session("p1", "x")  # no user storage in tests: no error
    assert last_session("p1") is None
