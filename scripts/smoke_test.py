"""End-to-end smoke test: spawn the MCP server over stdio and exercise its
core tools, including a real `nat validate` round trip on the bundled
hello_world example."""
from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def _safe(s: str) -> str:
    """Avoid UnicodeEncodeError when printing nat output on a cp1252 terminal."""
    return s.encode("ascii", "replace").decode("ascii")


async def main() -> int:
    server = StdioServerParameters(
        command=sys.executable,
        args=["-m", "nemo_agent_mcp"],
        cwd=str(Path(__file__).resolve().parents[1]),
    )

    async with stdio_client(server) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            print("=== tools ===")
            tools = await session.list_tools()
            for t in tools.tools:
                first = (t.description or "").splitlines()[0] if t.description else ""
                print(f"  - {t.name}: {first}")

            print("\n=== resources ===")
            resources = await session.list_resources()
            for r in resources.resources:
                print(f"  - {r.uri}: {r.name}")

            print("\n=== nat_summary ===")
            result = await session.call_tool("nat_summary", {})
            payload = json.loads(result.content[0].text)
            print(f"  counts: {payload['counts']}")
            print(f"  agents: {payload['agents']}")
            print(f"  llm_providers: {payload['llm_providers']}")

            print("\n=== get_component_schema function/react_agent ===")
            result = await session.call_tool(
                "get_component_schema",
                {"component_type": "function", "name": "react_agent"},
            )
            schema = json.loads(result.content[0].text)
            print(f"  config_class: {schema['config_class']}")
            print(f"  fields: {list(schema['schema']['properties'].keys())[:8]}...")

            print("\n=== list_examples ===")
            result = await session.call_tool("list_examples", {})
            items = [json.loads(c.text) for c in result.content if c.type == "text"]
            for ex in items:
                print(f"  - {ex['name']} ({ex['size_bytes']}b)")

            print("\n=== copy hello_world -> workflows/hello ===")
            result = await session.call_tool(
                "copy_example_to_workflows",
                {"example_name": "hello_world", "workflow_name": "hello", "overwrite": True},
            )
            copied = json.loads(result.content[0].text)
            print(f"  wrote: {copied['path']} ({copied['size_bytes']}b)")

            print("\n=== validate_workflow hello ===")
            result = await session.call_tool("validate_workflow", {"name": "hello"})
            data = json.loads(result.content[0].text)
            print(f"  ok={data['ok']} rc={data['returncode']}")
            stdout_lines = (data.get("stdout") or "").splitlines()
            for line in stdout_lines[:8]:
                print(f"    {_safe(line)}")
            if len(stdout_lines) > 8:
                print(f"    ... ({len(stdout_lines) - 8} more lines)")

            print("\n=== env_status ===")
            result = await session.call_tool("env_status", {})
            env = json.loads(result.content[0].text)
            print(f"  python: {env['python']}")
            print(f"  api_keys_present: {env['api_keys_present']}")
            print(f"  nvidia_nat_packages: {[p['name'] for p in env['nvidia_nat_packages']]}")

            assert data["ok"], "validate_workflow must succeed for hello example"

    print("\nAll checks passed.")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
