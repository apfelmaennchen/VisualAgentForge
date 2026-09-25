"""The UI event bus: sync and async listeners, a failing one does not stop the others."""

import asyncio

from visual_agent_forge.frontend.components.event_bus import EventBus


def test_all_listeners_get_the_event_even_if_one_fails():
    bus, seen = EventBus(), []

    def broken(data):
        raise RuntimeError("page closed")

    async def later(data):
        seen.append(("async", data))

    bus.on("changed", broken)
    bus.on("changed", lambda data: seen.append(("sync", data)))
    bus.on("changed", later)

    async def scenario():
        bus.emit("changed", 1)
        await asyncio.sleep(0)
        await asyncio.sleep(0)

    asyncio.run(scenario())
    assert seen == [("sync", 1), ("async", 1)]
    assert not bus._tasks  # finished tasks are released

    bus.off("changed", later)
    bus.emit("changed", 2)  # outside an event loop: async listeners are gone, sync still called
    assert seen[-1] == ("sync", 2)
