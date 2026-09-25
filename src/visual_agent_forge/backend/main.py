import sys
from pathlib import Path

root_dir = Path(__file__).resolve().parent.parent
if str(root_dir) not in sys.path:
    sys.path.insert(0, str(root_dir))

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from contextlib import asynccontextmanager

from visual_agent_forge.backend.api.errors import install_error_handlers
from visual_agent_forge.backend.api.v1.router import api_router
from visual_agent_forge.backend.core.database import close_all_engines
from visual_agent_forge.config import settings

# ToDo align with frontend/main.py

@asynccontextmanager
async def lifespan(app: FastAPI):
    # Startup
    settings.VAF_DIR.mkdir(parents=True, exist_ok=True)  # config loads the app .env files

    yield
    close_all_engines()


app = FastAPI(
    title="Visual Agent Forge API",
    version="1.0.0",
    lifespan=lifespan
)

app.include_router(api_router, prefix="/api/v1")
install_error_handlers(app)

@app.get("/", include_in_schema=False)
async def root_redirect():
    """Root leitet direkt auf /ui weiter."""
    return RedirectResponse(url="/api/v1/gui/launch")


@app.get("/health", tags=["system"])
async def health_check():
    return {"status": "ok"}