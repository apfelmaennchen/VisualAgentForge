# backend/api/v1/router.py
from fastapi import APIRouter

from visual_agent_forge.backend.api.v1.endpoints import sessions, agents, knowledge, flows, jobs, projects, skills, files, tools, dashboard, tasks, hooks

api_router = APIRouter()

api_router.include_router(projects.router, prefix="/projects", tags=["projects"])
api_router.include_router(jobs.router, prefix="/jobs", tags=["jobs"])
api_router.include_router(agents.router, prefix="/agents", tags=["agents"])
api_router.include_router(sessions.router, prefix="/sessions", tags=["sessions"])
api_router.include_router(knowledge.router, prefix="/knowledge", tags=["knowledge"])
api_router.include_router(skills.router, prefix="/skills", tags=["skills"])
api_router.include_router(flows.router, prefix="/flows", tags=["flows"])
api_router.include_router(files.router, prefix="/files", tags=["files"])
api_router.include_router(tools.router, prefix="/tools", tags=["tools"])
api_router.include_router(tasks.router, prefix="/tasks", tags=["tasks"])

api_router.include_router(dashboard.router, prefix="/dashboard", tags=["dashboard"])
# Without the project key: the token in the URL is the secret (webhook triggers)
api_router.include_router(hooks.router, prefix="/hooks", tags=["hooks"])
