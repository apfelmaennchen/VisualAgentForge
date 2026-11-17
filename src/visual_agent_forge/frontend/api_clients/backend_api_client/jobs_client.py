from typing import AsyncGenerator, Optional, Tuple
import httpx

from pydantic import ValidationError

from visual_agent_forge.schemas.job_stream_event import (
    ApprovalDecisionRequest,
    ErrorEvent,
    JobStreamEvent,
    JobStreamEventAdapter,
)
from visual_agent_forge.schemas.jobs import JOB_STARTED, JobListResponse, JobRequest, JobStartResponse, ModelRequest
from visual_agent_forge.frontend.api_clients.backend_api_client.errors import error_text


class JobsClient:
    """Sub-client for all /api/v1/jobs/... endpoints."""

    def __init__(self, client: httpx.AsyncClient, base_url: str):
        self._client = client
        self._base_url = base_url

    async def start(
        self,
        agent_id: str,
        session_id: str,
        prompt: Optional[str] = None,
        task_id: Optional[str] = None,
        task_inputs: Optional[dict] = None,
    ) -> Tuple[Optional[str], Optional[str]]:
        """Starts an execution job: a prompt, or a task with its inputs (run
        like a flow step, with the task's answer format)."""
        url = f"{self._base_url}/api/v1/jobs/run"
        try:
            # Validated client-side against the same model the endpoint uses,
            # so an invalid request fails here instead of as a backend 422.
            request = JobRequest(agent_id=agent_id, prompt=prompt, session_id=session_id,
                                 task_id=task_id, task_inputs=task_inputs or {})
        except ValidationError as e:
            return None, f"Invalid job request: {e}"

        try:
            res = await self._client.post(
                url, json=request.model_dump(mode="json", exclude_none=True), timeout=10.0
            )
            if res.status_code in (200, 201):
                return JobStartResponse.model_validate(res.json()).job_id, None
            return None, f"Failed to start job ({res.status_code}): {res.text}"
        except ValidationError as e:
            return None, f"Unexpected start response: {e}"
        except httpx.HTTPError as e:
            return None, f"Error starting job: {e}"

    async def model_request(self, job_id: str) -> Tuple[Optional[ModelRequest], Optional[str]]:
        """The job's newest call to the model, as the running VAF kept it."""
        url = f"{self._base_url}/api/v1/jobs/{job_id}/model_request"
        try:
            res = await self._client.get(url, timeout=10.0)
            if res.status_code == 200:
                return ModelRequest.model_validate(res.json()), None
            return None, error_text(res)
        except ValidationError as e:
            return None, f"Unexpected response: {e}"
        except httpx.HTTPError as e:
            return None, f"Error loading the model call: {e}"

    async def cancel(self, job_id: str) -> Tuple[Optional[dict], Optional[str]]:
        """Cancels a running job."""
        url = f"{self._base_url}/api/v1/jobs/{job_id}/cancel"
        try:
            res = await self._client.post(url, timeout=10.0)
            if res.status_code == 200:
                return res.json(), None
            return None, f"Failed to cancel job ({res.status_code}): {res.text}"
        except httpx.HTTPError as e:
            return None, f"Error cancelling job: {e}"

    async def running_in_session(self, session_id: str) -> Tuple[Optional[dict], Optional[str]]:
        """The newest running job of a session (e.g. an agent step of a flow),
        or None. Returns (job, error); job has 'id', 'agent_id', 'session_id'."""
        url = f"{self._base_url}/api/v1/jobs"
        params = {"session_id": session_id, "status": JOB_STARTED, "limit": 1}
        try:
            res = await self._client.get(url, params=params, timeout=5.0)
        except httpx.HTTPError as e:
            return None, f"Error listing jobs: {e}"
        if res.status_code != 200:
            return None, f"Failed to list jobs ({res.status_code}): {res.text}"
        jobs = JobListResponse.model_validate(res.json()).jobs
        return (jobs[0].model_dump(mode="json") if jobs else None), None

    async def decide_approval(
        self, job_id: str, approval_id: str, approved: bool, comment: str | None = None
    ) -> Optional[str]:
        """Approves or rejects a tool call waiting for a person; returns an error text."""
        url = f"{self._base_url}/api/v1/jobs/{job_id}/approvals/{approval_id}"
        body = ApprovalDecisionRequest(approved=approved, comment=comment or None)
        try:
            res = await self._client.post(url, json=body.model_dump(mode="json"), timeout=10.0)
        except httpx.HTTPError as e:
            return f"Error sending the decision: {e}"
        if res.status_code == 200:
            return None
        return error_text(res)

    async def stream(self, job_id: str) -> AsyncGenerator[JobStreamEvent, None]:
        """Streams events for a running job via SSE.

        Every event is validated against the shared schema
        (visual_agent_forge.schemas.job_stream_event) and yielded as a
        typed object (StreamUpdateEvent/StopEvent/ErrorEvent) — no more
        guessing dict keys. A schema mismatch between backend and this
        client is delivered as a visible ErrorEvent instead of silently
        going nowhere.
        """
        url = f"{self._base_url}/api/v1/jobs/{job_id}/stream"

        try:
            async with self._client.stream("GET", url, timeout=None) as response:
                if response.status_code != 200:
                    yield ErrorEvent(
                        message=f"Stream failed with status {response.status_code}"
                    )
                    return

                async for line in response.aiter_lines():
                    if not line or not line.startswith("data:"):
                        # The backend only sends data: lines (see jobs.py
                        # stream_job), never event: lines — empty lines and
                        # keep-alive comments (": keep-alive") also end up here.
                        continue

                    data_str = line[5:].strip()
                    try:
                        yield JobStreamEventAdapter.validate_json(data_str)
                    except ValidationError as exc:
                        yield ErrorEvent(message=f"Malformed stream event: {exc}")
        except httpx.HTTPError as exc:
            # e.g. the connection broke off mid-stream: show it as a job
            # error instead of an unhandled traceback
            yield ErrorEvent(
                message=f"Lost the connection to the job's live stream ({exc}). "
                "The job may still be running; reload the session to see its result."
            )