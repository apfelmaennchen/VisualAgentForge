class ForgeError(Exception):
    """Base exception for all Visual Agent Forge domain errors."""

class InvalidAPIKeyError(ForgeError):
    """Raised when an X-API-Key is missing or unauthenticated."""

class ProjectConfigError(ForgeError):
    """Raised when projects.json is missing or corrupted."""