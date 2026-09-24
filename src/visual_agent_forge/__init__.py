"""Visual Agent Forge."""

from importlib.metadata import PackageNotFoundError, version

try:
    # One version for the sidebar, the API docs and the dashboard: the installed package's
    APP_VERSION = version("visual-agent-forge")
except PackageNotFoundError:
    APP_VERSION = "dev"
