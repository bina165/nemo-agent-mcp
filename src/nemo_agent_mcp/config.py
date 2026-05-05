"""Configuration constants for the MCP server."""
from __future__ import annotations

import os
from pathlib import Path


def _resolve_root() -> Path:
    """Resolve the project root.

    1. ``NEMO_AGENT_MCP_HOME`` env var if set.
    2. Otherwise the package's installed-from-source parent (works when run
       via ``uv run`` or ``python -m nemo_agent_mcp`` from the repo).
    """
    env = os.environ.get("NEMO_AGENT_MCP_HOME")
    if env:
        return Path(env).expanduser().resolve()
    here = Path(__file__).resolve()
    # src/nemo_agent_mcp/config.py -> repo root is parents[2]
    return here.parents[2]


ROOT = _resolve_root()
WORKFLOWS_DIR = ROOT / "workflows"
EXAMPLES_DIR = ROOT / "examples"
LOGS_DIR = ROOT / "logs"

for _d in (WORKFLOWS_DIR, EXAMPLES_DIR, LOGS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
