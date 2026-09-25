"""
Visual Agent Forge - Model setup banner
=======================================
Shown above the workspace when Ollama is not reachable or a configured
model is missing (VAF_DEFAULT_MODEL, the embeddings model, optionally the
vision model). *Pull* downloads it with a progress bar.

Pulls run in one process-wide task per model (ModelPuller), not in the
page: a reload or a second browser tab shows the same progress instead of
starting a second download of several gigabytes.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass

from nicegui import background_tasks, ui

from visual_agent_forge.backend.core.logger import logger
from visual_agent_forge import setup_check
from visual_agent_forge.setup_check import RequiredModel, SetupStatus


@dataclass
class PullState:
    status: str = "starting"
    fraction: float | None = None
    total: int | None = None
    error: str | None = None
    done: bool = False


class ModelPuller:
    """Process-wide downloads, one task per model name."""

    def __init__(self) -> None:
        self.states: dict[str, PullState] = {}
        self._tasks: dict[str, asyncio.Task] = {}

    def running(self, name: str) -> bool:
        task = self._tasks.get(name)
        return bool(task and not task.done())

    def start(self, name: str) -> None:
        if self.running(name):
            return
        self.states[name] = PullState()
        self._tasks[name] = background_tasks.create(self._pull(name), name=f"pull-{name}")

    async def _pull(self, name: str) -> None:
        state = self.states[name]
        logger.info(f"Model pull started: {name}.")
        try:
            async for progress in setup_check.pull_async(name):
                state.status = progress.status
                if progress.fraction is not None:
                    state.fraction, state.total = progress.fraction, progress.total
            state.done = True
            logger.info(f"Model pull finished: {name}.")
        except Exception as exc:  # shown in the banner; the user can retry
            state.error = str(exc)
            logger.warning(f"Model pull failed: {name}: {exc}")


puller = ModelPuller()


class ModelSetupBanner:
    def __init__(self, container: ui.column) -> None:
        self.container = container
        self.status: SetupStatus | None = None
        self._bars: dict[str, tuple[ui.linear_progress, ui.label]] = {}
        self._rechecked: set[str] = set()  # finished pulls already re-checked
        # Created here, in the page context: the card is re-rendered, the timer stays
        ui.timer(0.5, self._tick)

    async def load(self) -> None:
        self.status = await setup_check.check_async()
        self._render()

    def _render(self) -> None:
        self.container.clear()
        self._bars = {}
        status = self.status
        if status is None or (status.reachable and not status.missing_required
                              and not any(puller.running(m.name) for m in status.models)):
            self.container.set_visibility(False)
            return
        self.container.set_visibility(True)
        with self.container, ui.card().classes(
            "w-full p-3 gap-2 bg-amber-50 border border-amber-300 shadow-none"
        ):
            if not status.reachable:
                with ui.row().classes("w-full items-center gap-2 no-wrap"):
                    ui.icon("cloud_off").classes("text-amber-700 text-lg")
                    ui.label(
                        f"Ollama does not answer at {status.ollama_url}. Start Ollama "
                        "('ollama serve' or the Ollama app); agents cannot run without it."
                    ).classes("text-sm text-amber-900 flex-1")
                    ui.button("Check again", icon="refresh", on_click=self.load).props(
                        "flat dense no-caps color=primary"
                    )
                return
            with ui.row().classes("w-full items-center gap-2"):
                ui.icon("download").classes("text-amber-700 text-lg")
                ui.label("Models to download").classes("text-sm font-bold text-amber-900")
                ui.label(
                    "Models are several GB; the download continues if you close this page."
                ).classes("text-xs text-amber-800")
            for model in status.models:
                if model.pullable or model.name in puller.states:
                    self._model_row(model)

    def _model_row(self, model: RequiredModel) -> None:
        with ui.row().classes("w-full items-center gap-2 no-wrap"):
            ui.label(model.name).classes("text-sm font-mono w-56 flex-none")
            ui.label(
                f"{model.role} – {model.purpose}" + ("" if model.required else " (optional)")
            ).classes("text-xs text-slate-600 flex-1")
            bar = ui.linear_progress(value=0, show_value=False).props("rounded").classes("w-40 h-2")
            text = ui.label("").classes("text-xs text-slate-600 w-40")
            self._bars[model.name] = (bar, text)
            if not puller.running(model.name) and not puller.states.get(model.name, PullState()).done:
                ui.button(
                    "Pull", icon="download", on_click=lambda n=model.name: self._pull(n)
                ).props(f"dense no-caps {'unelevated color=primary' if model.required else 'flat color=primary'}")
        self._update_row(model.name)

    def _pull(self, name: str) -> None:
        puller.start(name)
        self._render()

    def _update_row(self, name: str) -> None:
        bar, text = self._bars.get(name, (None, None))
        state = puller.states.get(name)
        if bar is None:
            return
        bar.set_visibility(state is not None and not state.error)
        if state is None:
            text.set_text("")
        elif state.error:
            text.set_text(f"✘ {state.error[:80]}")
        elif state.done:
            bar.set_value(1.0)
            text.set_text("✔ installed")
        else:
            bar.set_value(state.fraction or 0)
            size = f" of {setup_check.format_size(state.total)}" if state.total else ""
            text.set_text(f"{(state.fraction or 0):.0%}{size}" if state.fraction is not None else state.status[:40])

    async def _tick(self) -> None:
        if self.container.is_deleted:
            return
        for name in list(self._bars):
            self._update_row(name)
        # A download finished: check once, the banner disappears when done
        finished = {n for n in self._bars if puller.states.get(n) and puller.states[n].done}
        if finished - self._rechecked and not any(puller.running(n) for n in self._bars):
            self._rechecked |= finished
            self.status = await setup_check.check_async()
            ui.notify(f"Installed: {', '.join(sorted(finished))}", color="positive")
            self._render()
