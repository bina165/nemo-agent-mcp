# nemo-agent-mcp

MCP server that lets Claude design, validate, run, and serve **NVIDIA NeMo
Agent Toolkit** (`nvidia-nat`) workflows end-to-end. Connect it to Claude Code
or Claude Desktop and ask the model to build agents — it has the full registry
of agents, tools, LLM providers, evaluators, and TTC strategies a typed-prompt
away.

## What's installed

- `nvidia-nat==1.6.0` (core runtime, CLI: `nat`)
- Plugins: `nvidia-nat-langchain`, `nvidia-nat-llama-index`, `nvidia-nat-mcp`
  (plus the transitively-pulled `nvidia-nat-core`, `-eval`, `-opentelemetry`,
  `-atif`)
- This MCP server, `nemo-agent-mcp`, exposing 20 tools, 6 resource templates,
  and one prompt to the model.

## Already wired up

The server is registered in your Claude Code config at user scope:

```
$ claude mcp list
nemo-agent: uv --project D:/Appload/nvidia/nemo-agent-mcp run nemo-agent-mcp - ✓ Connected
```

Restart Claude Code (or run `/mcp` in your session) to see the tools listed.
Tools surface as `mcp__nemo-agent__<tool-name>`.

## Quick start (in Claude Code)

1. Get a free **NVIDIA API key** at <https://build.nvidia.com> and add it to
   your environment so the LLM examples can call NIM:
   ```powershell
   setx NVIDIA_API_KEY "nvapi-..."
   ```
   Restart Claude Code so the new env var is inherited by the MCP subprocess.

2. Ask Claude something like:
   > Use the nemo-agent MCP server to copy `hello_world` into a fresh
   > workflow, validate it, then run it with the input "List three subspecies
   > of Aardvarks".

   Claude will call `copy_example_to_workflows`, `validate_workflow`, and
   `run_workflow` for you.

3. To design an agent from scratch, prompt Claude with the `design_agent`
   prompt (`/mcp` → choose `design_agent`) or just describe the goal — Claude
   will introspect the registry via `nat_summary` and `get_component_schema`
   and author the YAML for you.

## Tool surface

| Group         | Tool                                            | Purpose |
|---------------|-------------------------------------------------|---------|
| Discovery     | `nat_summary`                                   | counts + shortlists of agents/LLMs/etc. |
|               | `list_component_types`                          | valid `component_type` values |
|               | `list_components(component_type?)`              | list registered names per type |
|               | `get_component_schema(component_type, name)`    | JSON schema of YAML config block |
| Workflows     | `list_workflows`, `read_workflow`, `write_workflow`, `delete_workflow` | CRUD on `workflows/*.yaml` |
| Examples      | `list_examples`, `read_example`, `copy_example_to_workflows` | bundled starter configs |
| Execution     | `validate_workflow`                             | `nat validate` |
|               | `run_workflow(name, input_text)`                | `nat run` (synchronous) |
|               | `serve_workflow(name, port?)`                   | `nat serve` (FastAPI, background) |
|               | `serve_workflow_as_mcp(name, port?)`            | `nat start mcp` (publish workflow as MCP) |
|               | `list_servers`, `get_server_log_tail`, `stop_server` | manage background servers |
| Environment   | `env_status`                                    | which API keys + plugins are present |
|               | `install_plugin(package)`                       | `uv add` an `nvidia-nat-*` plugin |

## Resources

- `nemo://summary` — registry summary
- `nemo://components/{component_type}` — names per type
- `nemo://schema/{component_type}/{name}` — full JSON schema
- `nemo://workflows`, `nemo://workflows/{name}` — saved workflows
- `nemo://examples`, `nemo://examples/{name}` — bundled examples

## Bundled examples

Located in `examples/`:

- `hello_world.yaml` — Wikipedia ReAct agent (NIM)
- `multi_tool_react.yaml` — ReAct + Tavily + Wikipedia + datetime
- `tool_calling_agent.yaml` — native tool-calling agent
- `rewoo_agent.yaml` — plan-then-execute pattern
- `openai_react.yaml` — ReAct backed by OpenAI

## Project layout

```
nemo-agent-mcp/
├── pyproject.toml          # uv-managed; depends on nvidia-nat[+plugins], mcp
├── .mcp.json               # project-scope MCP registration (auto-detected)
├── .env.example            # API key template
├── examples/               # ready-made starter workflows
├── workflows/              # your agent configs (created/managed via MCP)
├── logs/                   # background-server stdout/stderr captures
├── scripts/
│   ├── smoke_test.py       # standalone E2E test (uv run python scripts/smoke_test.py)
│   ├── connect_to_claude.bat
│   └── connect_to_claude.ps1
└── src/nemo_agent_mcp/
    ├── server.py           # FastMCP server, all tools/resources/prompts
    ├── nat_introspect.py   # registry walker + schema generator
    ├── workflow_ops.py     # YAML CRUD + nat-CLI subprocess wrappers
    └── config.py           # paths, env-driven home directory
```

## Re-running the smoke test

```powershell
cd D:/Appload/nvidia/nemo-agent-mcp
uv run python scripts/smoke_test.py
```

Should end with `All checks passed.` and report 33 functions + 8 agents
registered locally.

## Re-registering with Claude

If you ever delete the user-scope entry:

```powershell
& "$env:APPDATA\Claude\claude-code\2.1.121\claude.exe" mcp add nemo-agent --scope user `
    -- uv --project D:/Appload/nvidia/nemo-agent-mcp run nemo-agent-mcp
```

Or run `scripts/connect_to_claude.ps1` from inside the project.

## API keys the examples expect

| Variable           | Used by                                                    |
|--------------------|------------------------------------------------------------|
| `NVIDIA_API_KEY`   | NIM-backed examples (`hello_world`, `multi_tool_react`, …) |
| `OPENAI_API_KEY`   | `openai_react.yaml`                                        |
| `TAVILY_API_KEY`   | `multi_tool_react.yaml` (web search)                       |
| `LANGSMITH_API_KEY`| optional tracing                                           |

`env_status` reports which of these are visible to the MCP subprocess.

## Adding more NAT plugins

The model can call `install_plugin("nvidia-nat-<thing>")` itself, restricted to
`nvidia-nat-*` packages. Common ones:

- `nvidia-nat-crewai`, `nvidia-nat-semantic-kernel` — extra agent frameworks
- `nvidia-nat-redis`, `nvidia-nat-mem0ai`, `nvidia-nat-zep-cloud` — memory backends
- `nvidia-nat-milvus`, `nvidia-nat-weaviate` — retrievers
- `nvidia-nat-profiling`, `nvidia-nat-test` — observability + harnesses

After install, restart the MCP server (Claude Code → `/mcp` → reconnect, or
restart Claude Code) so the new entry points get discovered.
