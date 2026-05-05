"""Workflow file management + execution wrappers around the `nat` CLI."""
from __future__ import annotations

import os
import shlex
import signal
import subprocess
import sys
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .config import WORKFLOWS_DIR, EXAMPLES_DIR, LOGS_DIR


# ---------- workflow file helpers ----------

def _ensure_yaml_path(name: str) -> Path:
    """Resolve `name` to an absolute path inside the workflows directory.

    Accepts ``name`` with or without ``.yaml``/``.yml``. Refuses paths that
    escape the workflows directory.
    """
    raw = name.strip()
    if not raw:
        raise ValueError("workflow name is required")
    if not raw.endswith((".yaml", ".yml")):
        raw = raw + ".yaml"
    target = (WORKFLOWS_DIR / raw).resolve()
    workflows_root = WORKFLOWS_DIR.resolve()
    if workflows_root not in target.parents and target != workflows_root:
        raise ValueError(f"workflow path escapes workflows root: {target}")
    return target


def list_workflows() -> list[dict[str, Any]]:
    out = []
    for p in sorted(WORKFLOWS_DIR.glob("*.y*ml")):
        try:
            data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except Exception as exc:
            data = {"_parse_error": str(exc)}
        wf = data.get("workflow", {}) if isinstance(data, dict) else {}
        out.append({
            "name": p.stem,
            "path": str(p),
            "size_bytes": p.stat().st_size,
            "workflow_type": wf.get("_type"),
            "llm": wf.get("llm_name"),
            "tools": wf.get("tool_names"),
        })
    return out


def read_workflow(name: str) -> dict[str, Any]:
    path = _ensure_yaml_path(name)
    if not path.exists():
        raise FileNotFoundError(f"workflow not found: {path}")
    text = path.read_text(encoding="utf-8")
    return {"name": path.stem, "path": str(path), "content": text}


def write_workflow(name: str, yaml_content: str, overwrite: bool = False) -> dict[str, Any]:
    path = _ensure_yaml_path(name)
    if path.exists() and not overwrite:
        raise FileExistsError(
            f"workflow already exists: {path}. Pass overwrite=True to replace."
        )
    # Validate YAML before writing so we never persist garbage.
    parsed = yaml.safe_load(yaml_content)
    if not isinstance(parsed, dict):
        raise ValueError("YAML must be a mapping at the top level")
    path.write_text(yaml_content, encoding="utf-8")
    return {"name": path.stem, "path": str(path), "size_bytes": path.stat().st_size}


def delete_workflow(name: str) -> dict[str, Any]:
    path = _ensure_yaml_path(name)
    if not path.exists():
        raise FileNotFoundError(f"workflow not found: {path}")
    path.unlink()
    return {"deleted": str(path)}


# ---------- nat CLI wrappers ----------

def _python_exe() -> str:
    return sys.executable


def _nat_executable() -> str:
    """Path to the `nat` entry-point script in the venv that hosts the MCP
    server. ``nat`` does not expose a ``__main__`` module, so we cannot use
    ``python -m nat``."""
    py = Path(sys.executable)
    if os.name == "nt":
        cand = py.parent / "nat.exe"
    else:
        cand = py.parent / "nat"
    if cand.exists():
        return str(cand)
    # Fallback: rely on PATH.
    return "nat"


def _nat_argv(*args: str) -> list[str]:
    return [_nat_executable(), *args]


def _run_subprocess(
    argv: list[str],
    env: dict[str, str] | None = None,
    timeout_seconds: int = 600,
) -> dict[str, Any]:
    proc_env = os.environ.copy()
    # nat prints Unicode (✓/✗) to stdout, which crashes on the Windows default
    # cp1252 codec. Force UTF-8 for the child process.
    proc_env.setdefault("PYTHONUTF8", "1")
    proc_env.setdefault("PYTHONIOENCODING", "utf-8")
    if env:
        proc_env.update(env)
    try:
        completed = subprocess.run(
            argv,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout_seconds,
            env=proc_env,
            cwd=str(WORKFLOWS_DIR.parent),
        )
    except subprocess.TimeoutExpired as exc:
        return {
            "ok": False,
            "timeout": True,
            "stdout": (exc.stdout or b"").decode("utf-8", "replace") if isinstance(exc.stdout, (bytes, bytearray)) else (exc.stdout or ""),
            "stderr": (exc.stderr or b"").decode("utf-8", "replace") if isinstance(exc.stderr, (bytes, bytearray)) else (exc.stderr or ""),
            "command": shlex.join(argv),
        }
    return {
        "ok": completed.returncode == 0,
        "returncode": completed.returncode,
        "stdout": completed.stdout,
        "stderr": completed.stderr,
        "command": shlex.join(argv),
    }


def validate_workflow(name: str) -> dict[str, Any]:
    path = _ensure_yaml_path(name)
    return _run_subprocess(_nat_argv("validate", "--config_file", str(path)))


def run_workflow(name: str, input_text: str, timeout_seconds: int = 600) -> dict[str, Any]:
    path = _ensure_yaml_path(name)
    return _run_subprocess(
        _nat_argv("run", "--config_file", str(path), "--input", input_text),
        timeout_seconds=timeout_seconds,
    )


# ---------- background server tracking ----------

@dataclass
class _ServerEntry:
    server_id: str
    name: str
    kind: str  # "fastapi" or "mcp"
    port: int | None
    process: subprocess.Popen
    log_path: Path
    started_at: float = field(default_factory=time.time)
    tail: deque[str] = field(default_factory=lambda: deque(maxlen=300))


_SERVERS: dict[str, _ServerEntry] = {}
_SERVERS_LOCK = threading.Lock()


def _drain_logs(entry: _ServerEntry) -> None:
    """Background thread: copy subprocess stdout/stderr to a tail buffer + log file."""
    assert entry.process.stdout is not None
    with entry.log_path.open("w", encoding="utf-8", errors="replace") as logf:
        for line in entry.process.stdout:
            entry.tail.append(line.rstrip("\n"))
            logf.write(line)
            logf.flush()


def _start_server(name: str, kind: str, port: int | None) -> dict[str, Any]:
    path = _ensure_yaml_path(name)
    server_id = uuid.uuid4().hex[:10]
    log_path = LOGS_DIR / f"{kind}_{name.rsplit('.', 1)[0]}_{server_id}.log"

    if kind == "fastapi":
        argv = _nat_argv("serve", "--config_file", str(path))
        if port is not None:
            argv.extend(["--port", str(port)])
    elif kind == "mcp":
        argv = _nat_argv(
            "start",
            "mcp",
            "--config_file",
            str(path),
        )
        if port is not None:
            argv.extend(["--port", str(port)])
    else:
        raise ValueError(f"unknown server kind: {kind}")

    proc_env = os.environ.copy()
    proc_env.setdefault("PYTHONUTF8", "1")
    proc_env.setdefault("PYTHONIOENCODING", "utf-8")
    proc = subprocess.Popen(
        argv,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        encoding="utf-8",
        errors="replace",
        bufsize=1,
        env=proc_env,
        cwd=str(WORKFLOWS_DIR.parent),
        creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    entry = _ServerEntry(
        server_id=server_id,
        name=name,
        kind=kind,
        port=port,
        process=proc,
        log_path=log_path,
    )
    threading.Thread(target=_drain_logs, args=(entry,), daemon=True).start()
    with _SERVERS_LOCK:
        _SERVERS[server_id] = entry
    return {
        "server_id": server_id,
        "name": name,
        "kind": kind,
        "port": port,
        "pid": proc.pid,
        "log_path": str(log_path),
        "command": shlex.join(argv),
    }


def serve_workflow(name: str, port: int | None = None) -> dict[str, Any]:
    return _start_server(name, "fastapi", port)


def serve_workflow_as_mcp(name: str, port: int | None = None) -> dict[str, Any]:
    return _start_server(name, "mcp", port)


def list_servers() -> list[dict[str, Any]]:
    out = []
    with _SERVERS_LOCK:
        for sid, entry in list(_SERVERS.items()):
            rc = entry.process.poll()
            out.append({
                "server_id": sid,
                "name": entry.name,
                "kind": entry.kind,
                "port": entry.port,
                "pid": entry.process.pid,
                "running": rc is None,
                "returncode": rc,
                "started_at": entry.started_at,
                "log_path": str(entry.log_path),
            })
    return out


def get_server_log_tail(server_id: str, lines: int = 80) -> dict[str, Any]:
    with _SERVERS_LOCK:
        entry = _SERVERS.get(server_id)
        if entry is None:
            raise KeyError(f"unknown server_id: {server_id}")
        tail = list(entry.tail)[-lines:]
    return {
        "server_id": server_id,
        "running": entry.process.poll() is None,
        "lines": tail,
    }


def stop_server(server_id: str) -> dict[str, Any]:
    with _SERVERS_LOCK:
        entry = _SERVERS.pop(server_id, None)
    if entry is None:
        raise KeyError(f"unknown server_id: {server_id}")
    proc = entry.process
    if proc.poll() is None:
        try:
            if os.name == "nt":
                proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
            else:
                proc.terminate()
            proc.wait(timeout=10)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
    return {
        "server_id": server_id,
        "name": entry.name,
        "kind": entry.kind,
        "stopped_returncode": proc.returncode,
    }


# ---------- examples ----------

def list_examples() -> list[dict[str, Any]]:
    out = []
    for p in sorted(EXAMPLES_DIR.glob("*.y*ml")):
        out.append({"name": p.stem, "path": str(p), "size_bytes": p.stat().st_size})
    return out


def read_example(name: str) -> dict[str, Any]:
    target = (EXAMPLES_DIR / (name if name.endswith((".yaml", ".yml")) else name + ".yaml")).resolve()
    if EXAMPLES_DIR.resolve() not in target.parents:
        raise ValueError("path escapes examples directory")
    if not target.exists():
        raise FileNotFoundError(f"example not found: {target}")
    return {
        "name": target.stem,
        "path": str(target),
        "content": target.read_text(encoding="utf-8"),
    }


def copy_example_to_workflows(example_name: str, workflow_name: str | None = None,
                              overwrite: bool = False) -> dict[str, Any]:
    src = read_example(example_name)
    target_name = workflow_name or src["name"]
    return write_workflow(target_name, src["content"], overwrite=overwrite)
