import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from dotenv import load_dotenv

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from contextlib import asynccontextmanager

from visual_agent_forge.backend.api.v1.router import api_router
from visual_agent_forge.backend.core.database import _engines

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    load_dotenv()
    workspace = Path.home() / "VisualAgentForge"
    workspace.mkdir(parents=True, exist_ok=True)

    yield

    # Shutdown
    for db_path, engine in _engines.items():
        engine.dispose()
    _engines.clear()


app = FastAPI(
    title="Visual Agent Forge API",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(api_router, prefix="/api/v1")

@app.get("/", include_in_schema=False)
async def root_redirect():
    """Root leitet direkt auf /ui weiter."""
    return RedirectResponse(url="/api/v1/gui/launch")


@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok"}