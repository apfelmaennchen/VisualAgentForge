"""
Visual Agent Forge - Projects of the UI
=======================================
The backend authenticates every request with a project API key and keeps
only its hash (projects.json). The UI keeps the keys it knows in its own
file next to it (settings.PROJECT_KEYS_JSON, readable by the user only):

    {"active": "<project id>",
     "projects": {"<project id>": {"id", "name", "slug", "api_key"}}}

Each project gets its own API client and its own job/flow-run stores, so a
job keeps streaming in its project while the UI shows another one. The
active project is stored in the file, so it survives a restart.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from pydantic import BaseModel

from visual_agent_forge.config import settings
from visual_agent_forge.frontend.api_clients.backend_api_client import BackendApiClient
from visual_agent_forge.frontend.components.chat_ui.session_job_store import SessionJobStore
from visual_agent_forge.frontend.components.flow_ui.flow_run_store import FlowRunStore

_SLUG = re.compile(r"[^a-z0-9_-]+")

# Key that was hard-coded in frontend/main.py before projects had a UI; it
# is imported once if it still belongs to a project, then no longer needed.
LEGACY_API_KEY = "vaf_live_OwqCalJSbIcan-FuLPBlGzJROw9Jhytr"


def project_slug(name: str) -> str:
    """Folder name for a project name: 'Kunde Müller GmbH' -> 'kunde_m_ller_gmbh'."""
    slug = _SLUG.sub("_", (name or "").strip().lower()).strip("_-")
    return slug[:64]


class ProjectKey(BaseModel):
    id: str
    name: str
    slug: str
    api_key: str


def storage_secret(path: Path) -> str:
    """The secret that signs NiceGUI's browser storage cookie, made at the
    first start and kept in the data folder (mode 0600). A fixed secret in
    the code would let anyone who knows it forge the cookie of every VAF."""
    try:
        return path.read_text(encoding="utf-8").strip()
    except FileNotFoundError:
        pass
    path.parent.mkdir(parents=True, exist_ok=True)
    secret = secrets.token_urlsafe(32)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".storage_secret.")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(secret)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        Path(tmp).unlink(missing_ok=True)
        raise
    return secret


class ProjectKeyring:
    """The JSON file with the projects' API keys."""

    def __init__(self, path: Path) -> None:
        self.path = Path(path)

    def _load(self) -> dict[str, Any]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {"active": None, "projects": {}}
        except (OSError, ValueError) as exc:
            raise RuntimeError(f"Cannot read {self.path}: {exc}") from exc
        data.setdefault("projects", {})
        data.setdefault("active", None)
        return data

    def _save(self, data: dict[str, Any]) -> None:
        """Atomic write, file mode 0600 (the keys give full project access)."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".project_keys.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise

    def projects(self) -> list[ProjectKey]:
        entries = [ProjectKey(**p) for p in self._load()["projects"].values()]
        return sorted(entries, key=lambda p: p.name.lower())

    def get(self, project_id: str) -> ProjectKey | None:
        entry = self._load()["projects"].get(project_id)
        return ProjectKey(**entry) if entry else None

    def active_id(self) -> str | None:
        data = self._load()
        if data["active"] in data["projects"]:
            return data["active"]
        projects = self.projects()
        return projects[0].id if projects else None

    def set_active(self, project_id: str) -> None:
        data = self._load()
        if project_id not in data["projects"]:
            raise KeyError(project_id)
        data["active"] = project_id
        self._save(data)

    def add(self, entry: ProjectKey, activate: bool = True) -> None:
        data = self._load()
        data["projects"][entry.id] = entry.model_dump()
        if activate:
            data["active"] = entry.id
        self._save(data)


@dataclass
class ProjectBundle:
    """Everything the UI needs to work in one project."""

    project: ProjectKey
    api_client: Any
    job_store: SessionJobStore
    flow_run_store: FlowRunStore


class ProjectWorkspace:
    def __init__(
        self,
        keyring: ProjectKeyring,
        client_factory: Callable[[str], Any] = lambda key: BackendApiClient(api_key=key),
    ) -> None:
        self.keyring = keyring
        self._client_factory = client_factory
        self._bundles: dict[str, ProjectBundle] = {}
        self._migrated = False

    def projects(self) -> list[ProjectKey]:
        return self.keyring.projects()

    def bundle(self, project_id: str) -> ProjectBundle | None:
        entry = self.keyring.get(project_id)
        if entry is None:
            return None
        cached = self._bundles.get(project_id)
        if cached and cached.project.api_key == entry.api_key:
            return cached
        client = self._client_factory(entry.api_key)
        bundle = ProjectBundle(entry, client, SessionJobStore(client), FlowRunStore(client))
        self._bundles[project_id] = bundle
        return bundle

    async def active(self) -> ProjectBundle | None:
        if not self._migrated:
            self._migrated = True
            if not self.keyring.projects():
                await self._import_keys()
        project_id = self.keyring.active_id()
        return self.bundle(project_id) if project_id else None

    def set_active(self, project_id: str) -> None:
        self.keyring.set_active(project_id)

    async def example_packs(self) -> list:
        """The example packs for the new-project dialog (empty if the backend
        cannot list them: the project then gets the core only)."""
        client = self._client_factory("")
        try:
            packs, _ = await client.projects.example_packs()
        finally:
            await client.close()
        return packs

    async def create(self, name: str, examples: list[str] | None = None) -> tuple[ProjectKey | None, str | None]:
        """Creates the project in the backend and stores its key."""
        name = (name or "").strip()
        slug = project_slug(name)
        if not slug:
            return None, "Please enter a name with letters or digits."
        client = self._client_factory("")
        try:
            created, err = await client.projects.create(name=name, slug=slug, examples=examples)
        finally:
            await client.close()
        if err:
            return None, err
        entry = ProjectKey(
            id=created.project_id, name=created.name, slug=created.slug, api_key=created.api_key,
        )
        self.keyring.add(entry)
        return entry, None

    async def connect(self, api_key: str) -> tuple[ProjectKey | None, str | None]:
        """Adds an existing project by its API key (checked by the backend)."""
        api_key = (api_key or "").strip()
        if not api_key:
            return None, "Please paste the project's API key."
        client = self._client_factory(api_key)
        try:
            info, err = await client.projects.resolve()
        finally:
            await client.close()
        if err or not info:
            return None, "The backend does not know this key." if err and "401" in err else err
        entry = ProjectKey(id=info.id, name=info.name, slug=info.slug, api_key=api_key)
        self.keyring.add(entry)
        return entry, None

    async def _import_keys(self) -> None:
        """First start with an empty keyring: take over the key from the
        settings (VAF_API_KEY) or the formerly hard-coded one."""
        for key in (settings.API_KEY, LEGACY_API_KEY):
            if key:
                entry, _ = await self.connect(key)
                if entry:
                    return
