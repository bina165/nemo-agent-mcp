"""MCP server exposing the NVIDIA NeMo Agent Toolkit (`nvidia-nat`) to Claude.

Run as a stdio server:

    uv run nemo-agent-mcp
    # or
    uv run python -m nemo_agent_mcp

Connect from Claude Code via:

    claude mcp add nemo-agent --transport stdio -- \
        uv --project D:/Appload/nvidia/nemo-agent-mcp run nemo-agent-mcp
"""
from __future__ import annotations

import json
import shlex
import subprocess
import sys
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

from . import nat_introspect as introspect
from . import workflow_ops as ops
from .config import EXAMPLES_DIR, LOGS_DIR, ROOT, WORKFLOWS_DIR

mcp = FastMCP(
    name="nemo-agent-toolkit",
    instructions=(
        "Design, validate, run, and serve NVIDIA NeMo Agent Toolkit (`nvidia-nat`) "
        "workflows. Start by calling `nat_summary` to see what components are "
        "available locally, then `list_examples` for ready-made starting points. "
        "Workflow files live under the project's `workflows/` directory; examples "
        "under `examples/`. Use `validate_workflow` after every edit and "
        "`run_workflow` to execute. For long-running deployments use "
        "`serve_workflow` (FastAPI) or `serve_workflow_as_mcp` (publish as an MCP "
        "server itself) and inspect output via `get_server_log_tail`."
    ),
)


# ---------- discovery / introspection ----------

@mcp.tool()
def nat_summary() -> dict[str, Any]:
    """Return counts of registered NAT components and shortlists of agents,
    LLM providers, evaluators, ttc strategies, tracing exporters and tool
    wrappers. Use this first to see what's installed."""
    return introspect.summarize_registry()


@mcp.tool()
def list_component_types() -> list[str]:
    """List the valid component_type values accepted by `list_components` and
    `get_component_schema`."""
    return introspect.list_component_types()


@mcp.tool()
def list_components(component_type: str | None = None) -> dict[str, list[str]]:
    """List registered NAT component names. If `component_type` is omitted,
    returns names for every type. Common values: `function`, `function_group`,
    `llm_provider`, `embedder_provider`, `evaluator`, `ttc_strategy`,
    `tracing`, `tool_wrapper`, `retriever_provider`, `memory`."""
    return introspect.list_components(component_type)


@mcp.tool()
def get_component_schema(component_type: str, name: str) -> dict[str, Any]:
    """Return the JSON schema for a component's YAML config block (i.e. the
    pydantic model behind its `_type`). Use this before authoring or editing a
    workflow to pick valid fields."""
    return introspect.get_component_schema(component_type, name)


# ---------- workflow CRUD ----------

@mcp.tool()
def list_workflows() -> list[dict[str, Any]]:
    """List YAML workflows under the local `workflows/` directory."""
    return ops.list_workflows()


@mcp.tool()
def read_workflow(name: str) -> dict[str, Any]:
    """Read a YAML workflow by name (with or without `.yaml`)."""
    return ops.read_workflow(name)


@mcp.tool()
def write_workflow(name: str, yaml_content: str, overwrite: bool = False) -> dict[str, Any]:
    """Create a new YAML workflow under `workflows/<name>.yaml`. The content is
    validated as YAML before being persisted. Use `overwrite=True` to replace
    an existing file."""
    return ops.write_workflow(name, yaml_content, overwrite=overwrite)


@mcp.tool()
def delete_workflow(name: str) -> dict[str, Any]:
    """Delete a workflow YAML file from `workflows/`."""
    return ops.delete_workflow(name)


# ---------- examples ----------

@mcp.tool()
def list_examples() -> list[dict[str, Any]]:
    """List bundled example workflows under `examples/`."""
    return ops.list_examples()


@mcp.tool()
def read_example(name: str) -> dict[str, Any]:
    """Read a bundled example workflow by name."""
    return ops.read_example(name)


@mcp.tool()
def copy_example_to_workflows(
    example_name: str,
    workflow_name: str | None = None,
    overwrite: bool = False,
) -> dict[str, Any]:
    """Copy an `examples/<example_name>.yaml` into `workflows/<workflow_name>.yaml`."""
    return ops.copy_example_to_workflows(example_name, workflow_name, overwrite)


# ---------- execution ----------

@mcp.tool()
def validate_workflow(name: str) -> dict[str, Any]:
    """Run `nat validate --config_file workflows/<name>.yaml` and return the
    full subprocess result (stdout, stderr, returncode, command)."""
    return ops.validate_workflow(name)


@mcp.tool()
def run_workflow(name: str, input_text: str, timeout_seconds: int = 600) -> dict[str, Any]:
    """Run a workflow synchronously via `nat run`. Captures stdout/stderr.

    Note: NAT prints its result to stderr by default; check both streams.
    `NVIDIA_API_KEY` (or the relevant LLM provider key) must be set in the
    environment that launched the MCP server."""
    return ops.run_workflow(name, input_text, timeout_seconds=timeout_seconds)


@mcp.tool()
def serve_workflow(name: str, port: int | None = None) -> dict[str, Any]:
    """Start a workflow as a FastAPI server (`nat serve`) in the background.
    Returns a `server_id` you can pass to `get_server_log_tail` and
    `stop_server`."""
    return ops.serve_workflow(name, port)


@mcp.tool()
def serve_workflow_as_mcp(name: str, port: int | None = None) -> dict[str, Any]:
    """Publish a workflow as its own MCP server (`nat start mcp`). Useful for
    making the workflow itself callable from other MCP clients."""
    return ops.serve_workflow_as_mcp(name, port)


@mcp.tool()
def list_servers() -> list[dict[str, Any]]:
    """List background servers started via `serve_workflow*`."""
    return ops.list_servers()


@mcp.tool()
def get_server_log_tail(server_id: str, lines: int = 80) -> dict[str, Any]:
    """Return the last `lines` lines from a background server's combined
    stdout/stderr."""
    return ops.get_server_log_tail(server_id, lines)


@mcp.tool()
def stop_server(server_id: str) -> dict[str, Any]:
    """Stop a background server started via `serve_workflow*`."""
    return ops.stop_server(server_id)


# ---------- environment ----------

@mcp.tool()
def env_status() -> dict[str, Any]:
    """Report whether common LLM provider API keys are present and which
    `nvidia-nat-*` packages are installed. Never returns the secret values
    themselves — only booleans."""
    keys = [
        "NVIDIA_API_KEY",
        "OPENAI_API_KEY",
        "AZURE_OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "TAVILY_API_KEY",
        "AWS_ACCESS_KEY_ID",
        "HUGGINGFACE_API_KEY",
        "GITHUB_TOKEN",
        "LANGSMITH_API_KEY",
    ]
    import os
    presence = {k: bool(os.environ.get(k)) for k in keys}

    try:
        from importlib.metadata import distributions
        pkgs = sorted(
            ({"name": d.metadata["Name"], "version": d.version}
             for d in distributions()
             if (d.metadata["Name"] or "").startswith("nvidia-nat")),
            key=lambda p: p["name"],
        )
    except Exception:
        pkgs = []

    return {
        "root": str(ROOT),
        "workflows_dir": str(WORKFLOWS_DIR),
        "examples_dir": str(EXAMPLES_DIR),
        "logs_dir": str(LOGS_DIR),
        "python": sys.version.split()[0],
        "api_keys_present": presence,
        "nvidia_nat_packages": pkgs,
    }


@mcp.tool()
def install_plugin(package: str) -> dict[str, Any]:
    """Install an additional `nvidia-nat-*` plugin package via `uv add`.
    Restricted to packages whose name starts with `nvidia-nat`."""
    if not package.startswith("nvidia-nat"):
        raise ValueError(
            "install_plugin only accepts packages whose name begins with "
            "'nvidia-nat' (e.g. 'nvidia-nat-crewai')."
        )
    completed = subprocess.run(
        ["uv", "add", package],
        capture_output=True, text=True, cwd=str(ROOT), timeout=600,
    )
    return {
        "ok": completed.returncode == 0,
        "command": shlex.join(["uv", "add", package]),
        "stdout": completed.stdout,
        "stderr": completed.stderr,
    }


# ---------- resources ----------

@mcp.resource("nemo://summary")
def res_summary() -> str:
    return json.dumps(introspect.summarize_registry(), indent=2)


@mcp.resource("nemo://components/{component_type}")
def res_components(component_type: str) -> str:
    return json.dumps(introspect.list_components(component_type), indent=2)


@mcp.resource("nemo://schema/{component_type}/{name}")
def res_schema(component_type: str, name: str) -> str:
    return json.dumps(introspect.get_component_schema(component_type, name), indent=2)


@mcp.resource("nemo://workflows")
def res_workflows() -> str:
    return json.dumps(ops.list_workflows(), indent=2)


@mcp.resource("nemo://workflows/{name}")
def res_workflow(name: str) -> str:
    return ops.read_workflow(name)["content"]


@mcp.resource("nemo://examples")
def res_examples() -> str:
    return json.dumps(ops.list_examples(), indent=2)


@mcp.resource("nemo://examples/{name}")
def res_example(name: str) -> str:
    return ops.read_example(name)["content"]


# ---------- prompts ----------

@mcp.prompt()
def design_agent(goal: str, framework: str = "langchain") -> str:
    """Generate a design brief for a NAT agent that achieves `goal`."""
    return (
        f"Design a NeMo Agent Toolkit workflow that achieves this goal:\n\n  {goal}\n\n"
        f"Target framework: {framework}.\n\n"
        "Steps to take:\n"
        "1. Call `nat_summary` to see installed agents, LLM providers, tools.\n"
        "2. Pick a starting example with `list_examples` if one fits.\n"
        "3. For every component you plan to use, call `get_component_schema` "
        "to confirm its YAML keys and defaults.\n"
        "4. Author the workflow with `write_workflow`, then `validate_workflow`.\n"
        "5. Smoke-test with `run_workflow` and a representative input.\n"
    )


# ---------- entry point ----------

def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
