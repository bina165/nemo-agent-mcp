# Register the nemo-agent MCP server with Claude Code at user scope.

$ProjectDir = (Resolve-Path (Join-Path $PSScriptRoot "..")).Path
Write-Host "Registering nemo-agent MCP server..."
Write-Host "Project: $ProjectDir"

$claude = Get-Command claude -ErrorAction SilentlyContinue
if ($null -eq $claude) {
    Write-Host ""
    Write-Host "claude CLI not on PATH. Add manually by editing $env:USERPROFILE\.claude.json"
    Write-Host "and inserting under `"mcpServers`":"
    Write-Host ""
    Write-Host "  `"nemo-agent`": {"
    Write-Host "    `"type`": `"stdio`","
    Write-Host "    `"command`": `"uv`","
    Write-Host "    `"args`": [`"--project`", `"$ProjectDir`", `"run`", `"nemo-agent-mcp`"]"
    Write-Host "  }"
    exit 1
}

& claude mcp add nemo-agent --scope user -- uv --project $ProjectDir run nemo-agent-mcp
Write-Host ""
Write-Host "Done. Restart Claude Code, then run /mcp to verify the connection."
