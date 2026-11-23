"""Sub-client for all /api/v1/flows/... endpoints (flow definitions, runs and triggers)."""

from __future__ import annotations

from collections.abc import AsyncGenerator
from typing import Any, TypeVar

import httpx
from pydantic import BaseModel, TypeAdapter, ValidationError

from visual_agent_forge.schemas.flow_runs import (
    FlowInputRequest,
    FlowRestartRequest,
    FlowRunRequest,
    FlowRunResponse,
    FlowRunState,
    FlowRunSummary,
    FlowStopEvent,
    FlowStreamEvent,
    FlowStreamEventAdapter,
    FlowRunStatus,
    RunRecordResponse,
)
from visual_agent_forge.schemas.flows import (
    FlowCheckRequest,
    FlowCheckResponse,
    FlowInfo,
    FlowProblem,
)
from visual_agent_forge.schemas.triggers import TriggerEvent, TriggerFireInfo, TriggerInfo, TriggerUpdateRequest
from visual_agent_forge.frontend.api_clients.backend_api_client.errors import error_detail, error_text

T = TypeVar("T")
Result = tuple[T | None, str | None]

_FlowInfoList = TypeAdapter(list[FlowInfo])
_RunSummaryList = TypeAdapter(list[FlowRunSummary])
_TriggerList = TypeAdapter(list[TriggerInfo])


class FlowsClient:
    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base = f"{base_url}/api/v1/flows"

    async def _call(
        self,
        method: str,
        path: str,
        parse: Any,
        json: BaseModel | None = None,
        params: dict[str, Any] | None = None,
    ) -> Result:
        try:
            res = await self._client.request(
                method,
                f"{self._base}{path}",
                json=json.model_dump(mode="json", exclude_none=True) if json else None,
                params=params,
                timeout=15.0,
            )
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}"

        if res.status_code >= 400:
            return None, f"{error_text(res)} ({res.status_code})"
        try:
            return parse(res.json() if res.content else None), None
        except ValidationError as e:
            return None, f"Unexpected response: {e}"

    # --- definitions ---

    async def list(self) -> Result[list[FlowInfo]]:
        return await self._call("GET", "", _FlowInfoList.validate_python)

    async def get(self, flow_id: str) -> Result[FlowInfo]:
        return await self._call("GET", f"/{flow_id}", FlowInfo.model_validate)

    # --- triggers ---

    async def triggers(self, flow_id: str) -> Result[list[TriggerInfo]]:
        return await self._call("GET", f"/{flow_id}/triggers", _TriggerList.validate_python)

    async def set_trigger(self, flow_id: str, trigger_id: str, enabled: bool) -> Result[TriggerInfo]:
        return await self._call("PUT", f"/{flow_id}/triggers/{trigger_id}", TriggerInfo.model_validate,
                                json=TriggerUpdateRequest(enabled=enabled))

    async def rotate_trigger(self, flow_id: str, trigger_id: str) -> Result[TriggerInfo]:
        return await self._call("POST", f"/{flow_id}/triggers/{trigger_id}/rotate", TriggerInfo.model_validate)

    async def fire_trigger(self, flow_id: str, trigger_id: str) -> Result[TriggerFireInfo]:
        return await self._call("POST", f"/{flow_id}/triggers/{trigger_id}/fire", TriggerFireInfo.model_validate)

    # --- runs ---

    async def trigger_events(self, flow_id: str) -> AsyncGenerator[TriggerEvent, None]:
        """What the flow's triggers do, as it happens; ends when the
        connection does (the server stopped): the caller connects again."""
        url = f"{self._base}/{flow_id}/triggers/stream"
        try:
            async with self._client.stream("GET", url, timeout=None) as response:
                if response.status_code != 200:
                    await response.aread()
                    return
                async for line in response.aiter_lines():
                    if line.startswith("data:"):
                        try:
                            yield TriggerEvent.model_validate_json(line[5:].strip())
                        except ValidationError:
                            return
        except httpx.HTTPError:
            return

    async def check(
        self, text: str, flow_id: str | None = None, inputs: dict[str, Any] | None = None,
        whole: bool = False, task_files: list[str] | None = None, agent_files: list[str] | None = None,
    ) -> Result[list[FlowProblem]]:
        """Consistency check of (possibly unsaved) flow file content; `whole`
        adds YAML and schema errors (for a flow not in the editor yet), and
        checks the `task_files` and `agent_files` it brings along."""
        response, err = await self._call(
            "POST",
            "/check",
            FlowCheckResponse.model_validate,
            json=FlowCheckRequest(text=text, flow_id=flow_id, inputs=inputs, whole=whole,
                                  task_files=task_files or [], agent_files=agent_files or []),
        )
        return (response.problems if response else None), err

    async def run(
        self, flow_id: str, request: FlowRunRequest
    ) -> tuple[FlowRunResponse | None, str | None, list[FlowProblem]]:
        """Starts a run. If the consistency check blocks it, the third value
        holds the problems (and the error text says so)."""
        try:
            res = await self._client.post(
                f"{self._base}/{flow_id}/run",
                json=request.model_dump(mode="json", exclude_none=True),
                timeout=15.0,
            )
        except httpx.HTTPError as e:
            return None, f"Error connecting to backend: {e}", []
        if res.status_code >= 400:
            detail = error_detail(res)
            if res.status_code == 422 and isinstance(detail, dict) and "problems" in detail:
                problems = [FlowProblem.model_validate(p) for p in detail["problems"]]
                return None, detail.get("message", "Flow check failed"), problems
            # e.g. "Flow inputs: 'Topic' is required." for declared inputs
            return None, error_text(res), []
        try:
            return FlowRunResponse.model_validate(res.json()), None, []
        except ValidationError as e:
            return None, f"Unexpected response: {e}", []

    async def list_runs(
        self, flow_id: str | None = None, limit: int = 20
    ) -> Result[list[FlowRunSummary]]:
        params: dict[str, Any] = {"limit": limit}
        if flow_id:
            params["flow_id"] = flow_id
        return await self._call(
            "GET", "/executions", _RunSummaryList.validate_python, params=params
        )

    async def get_run(self, execution_id: str) -> Result[FlowRunState]:
        return await self._call(
            "GET", f"/executions/{execution_id}", FlowRunState.model_validate
        )

    async def delete_run(self, execution_id: str) -> Result[bool]:
        return await self._call(
            "DELETE", f"/executions/{execution_id}", lambda _body: True
        )

    async def run_record(self, execution_id: str) -> Result[RunRecordResponse]:
        return await self._call(
            "POST", f"/executions/{execution_id}/record", RunRecordResponse.model_validate
        )

    async def pause(self, execution_id: str) -> Result[FlowRunResponse]:
        return await self._control(execution_id, "pause")

    async def resume(self, execution_id: str) -> Result[FlowRunResponse]:
        return await self._control(execution_id, "resume")

    async def cancel(self, execution_id: str) -> Result[FlowRunResponse]:
        return await self._control(execution_id, "cancel")

    async def restart(
        self, execution_id: str, request: FlowRestartRequest
    ) -> Result[FlowRunResponse]:
        return await self._call(
            "POST",
            f"/executions/{execution_id}/restart",
            FlowRunResponse.model_validate,
            json=request,
        )

    async def submit_input(
        self, execution_id: str, request: FlowInputRequest
    ) -> Result[FlowRunResponse]:
        """Answers a step that awaits input; the run continues."""
        return await self._call(
            "POST",
            f"/executions/{execution_id}/input",
            FlowRunResponse.model_validate,
            json=request,
        )

    async def _control(self, execution_id: str, action: str) -> Result[FlowRunResponse]:
        return await self._call(
            "POST", f"/executions/{execution_id}/{action}", FlowRunResponse.model_validate
        )

    async def stream(self, execution_id: str) -> AsyncGenerator[FlowStreamEvent, None]:
        """Streams run events: a snapshot first, then updates until a stop
        event. Transport or schema problems end the stream with a FlowStopEvent
        (status failed) carrying the error text."""
        url = f"{self._base}/executions/{execution_id}/stream"
        try:
            async with self._client.stream("GET", url, timeout=None) as response:
                if response.status_code != 200:
                    await response.aread()
                    yield FlowStopEvent(
                        status=FlowRunStatus.FAILED,
                        error=f"Stream failed ({response.status_code}): {response.text}",
                    )
                    return
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue  # keep-alive comments / blank lines
                    try:
                        yield FlowStreamEventAdapter.validate_json(line[5:].strip())
                    except ValidationError as e:
                        yield FlowStopEvent(
                            status=FlowRunStatus.FAILED,
                            error=f"Malformed stream event: {e}",
                        )
                        return
        except httpx.HTTPError as e:
            yield FlowStopEvent(status=FlowRunStatus.FAILED, error=f"Stream error: {e}")
