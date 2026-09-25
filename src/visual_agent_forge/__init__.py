"""Visual Agent Forge.

Copyright (C) 2026 Stefan Förster. Licensed under the GNU Affero General
Public License v3.0 or later, see LICENSE.txt.
"""

from importlib.metadata import PackageNotFoundError, version

try:
    # One version for the sidebar, the API docs and the dashboard: the installed package's
    APP_VERSION = version("visual-agent-forge")
except PackageNotFoundError:
    APP_VERSION = "dev"

SOURCE_URL = "https://github.com/apfelmaennchen/VisualAgentForge"
