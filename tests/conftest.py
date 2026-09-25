import os
import sys
import tempfile
from pathlib import Path

# Make tests/flow_helpers.py importable as a plain module.
sys.path.insert(0, str(Path(__file__).parent))

# The tests never see the user's own setup: config.py loads ~/.env and
# ~/VisualAgentForge/.env at import (e.g. ALLOW_CLOUD_MODELS=true of someone
# using a cloud model) and VAF keeps its projects there. An empty home of
# their own, set before visual_agent_forge is imported.
_HOME = tempfile.mkdtemp(prefix="vaf-tests-home-")
for _name in ("HOME", "USERPROFILE"):
    os.environ[_name] = _HOME
os.environ["VAF_DIR"] = str(Path(_HOME) / "VisualAgentForge")
for _name in [n for n in os.environ if n.startswith("VAF_") and n != "VAF_DIR"] + ["ALLOW_CLOUD_MODELS"]:
    os.environ.pop(_name, None)
