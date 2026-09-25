"""
Shared wire contracts between backend and frontend.

Rule: modules in this package may only import from pydantic and the
standard library -- never from visual_agent_forge.backend or
visual_agent_forge.frontend. That keeps it importable from either side
without dragging the other one along.
"""
