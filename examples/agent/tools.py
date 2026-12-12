import json
import os
import subprocess
from pathlib import Path


def read_file(path: str, offset: int = 0, limit: int = 2000) -> str:
    p = Path(path)
    if not p.exists():
        return f"Error: {path} not found"
    if p.is_dir():
        entries = []
        for child in sorted(p.iterdir()):
            suffix = "/" if child.is_dir() else ""
            entries.append(f"{child.name}{suffix}")
        return "\n".join(entries)
    lines = p.read_text(errors="replace").splitlines()
    selected = lines[offset : offset + limit]
    return "\n".join(f"{i + offset + 1}: {line}" for i, line in enumerate(selected))


def write_file(path: str, content: str) -> str:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content)
    return f"Wrote {len(content)} bytes to {path}"


def list_files(path: str = ".") -> str:
    p = Path(path)
    if not p.exists():
        return f"Error: {path} not found"
    if not p.is_dir():
        return f"Error: {path} is not a directory"
    entries = []
    for child in sorted(p.iterdir()):
        suffix = "/" if child.is_dir() else ""
        entries.append(f"{child.name}{suffix}")
    return "\n".join(entries) or "(empty)"


def run_bash(command: str, timeout: int = 120) -> str:
    try:
        proc = subprocess.run(
            command,
            shell=True,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=os.getcwd(),
        )
    except subprocess.TimeoutExpired:
        return f"Error: command timed out after {timeout}s"
    out = proc.stdout
    err = proc.stderr
    result = ""
    if out:
        result += out
    if err:
        result += ("\n" if result else "") + err
    if proc.returncode != 0:
        result += ("\n" if result else "") + f"[exit code {proc.returncode}]"
    return result.strip() or "(no output)"


TOOL_DEFINITIONS = [
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a file or list a directory. Returns numbered lines for files.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Absolute or relative path"},
                    "offset": {
                        "type": "integer",
                        "description": "Line offset (0-indexed)",
                        "default": 0,
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max lines to read",
                        "default": 2000,
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write content to a file, creating parent directories if needed.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Path to write"},
                    "content": {"type": "string", "description": "File content"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List entries in a directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string", "description": "Directory path", "default": "."},
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_bash",
            "description": "Run a shell command and return stdout/stderr.",
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string", "description": "Shell command to run"},
                    "timeout": {
                        "type": "integer",
                        "description": "Timeout in seconds",
                        "default": 120,
                    },
                },
                "required": ["command"],
            },
        },
    },
]

_TOOL_IMPLS = {
    "read_file": read_file,
    "write_file": write_file,
    "list_files": list_files,
    "run_bash": run_bash,
}


def execute_tool(name: str, arguments: dict) -> str:
    fn = _TOOL_IMPLS.get(name)
    if not fn:
        return f"Error: unknown tool '{name}'"
    try:
        return str(fn(**arguments))
    except TypeError as e:
        return f"Error: invalid arguments for {name}: {e}"
    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"
