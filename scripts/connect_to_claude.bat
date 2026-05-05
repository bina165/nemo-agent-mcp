@echo off
REM Register this MCP server with Claude Code at user scope.
REM Run from anywhere; uses the absolute path to the project.

setlocal enabledelayedexpansion
set "PROJECT_DIR=%~dp0.."
for %%I in ("%PROJECT_DIR%") do set "PROJECT_DIR=%%~fI"

echo Registering nemo-agent MCP server at user scope...
echo Project: %PROJECT_DIR%

claude mcp add nemo-agent --scope user -- uv --project "%PROJECT_DIR%" run nemo-agent-mcp
if errorlevel 1 (
  echo.
  echo Direct registration failed. You can also add it manually by editing
  echo %USERPROFILE%\.claude.json and inserting under "mcpServers":
  echo.
  echo   "nemo-agent": {
  echo     "type": "stdio",
  echo     "command": "uv",
  echo     "args": ["--project", "%PROJECT_DIR%", "run", "nemo-agent-mcp"]
  echo   }
)

echo Done. Restart Claude Code, then run /mcp to verify the connection.
endlocal
