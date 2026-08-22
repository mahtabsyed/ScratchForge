"""Tool registry and permission layer (harness components #3 and #9).

v0 ships only read-only tools, so the whole harness sits on the safe side of
the reversibility test. Two safety properties are enforced here, in code, not
in a prompt:

  1. Least privilege: dispatch() refuses any tool not in the brief's scope, so
     an executor can never call a tool the orchestrator did not grant it.
  2. Path confinement: file tools cannot escape the configured root directory.

To add a write-capable tool later, set read_only=False and route it through the
approval hook in dispatch() (the reversibility gate).
"""

from __future__ import annotations

import fnmatch
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

MAX_READ_BYTES = 64_000  # cap a single file read, mirrors harness output limits
MAX_GREP_HITS = 100


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: Callable[[dict[str, Any]], str]
    read_only: bool = True


class PermissionError_(Exception):
    """Raised when an executor asks for a tool outside its granted scope."""


class Registry:
    def __init__(self, root: Path) -> None:
        self.root = root.resolve()
        self._tools: dict[str, Tool] = {}
        self._register_builtins()

    # -- public API ---------------------------------------------------------

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def all_names(self) -> list[str]:
        return sorted(self._tools)

    def neutral_schemas_for(self, scope: list[str]) -> list[dict[str, Any]]:
        """Provider-neutral tool definitions (name, description, JSON-Schema params).

        Each adapter wraps these in its own envelope, so the registry never has to
        know which model provider is underneath.
        """
        return [
            {"name": t.name, "description": t.description, "parameters": t.input_schema}
            for name in scope
            if (t := self._tools.get(name)) is not None
        ]

    def schemas_for(self, scope: list[str]) -> list[dict[str, Any]]:
        """Anthropic tool definitions for exactly the tools in `scope`."""
        return [
            {"name": t["name"], "description": t["description"], "input_schema": t["parameters"]}
            for t in self.neutral_schemas_for(scope)
        ]

    def openai_schemas_for(self, scope: list[str]) -> list[dict[str, Any]]:
        """OpenAI-compatible (function-calling) tool definitions for `scope`."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": t["parameters"],
                },
            }
            for t in self.neutral_schemas_for(scope)
        ]

    def dispatch(self, name: str, tool_input: dict[str, Any], scope: list[str]) -> tuple[str, bool]:
        """Run a tool. Returns (content, is_error).

        Enforces scope before anything runs (permission-at-dispatch), so this is
        the single choke point for the safety layer.
        """
        if name not in scope:
            return (f"Permission denied: '{name}' is not in this task's scope {scope}.", True)
        tool = self._tools.get(name)
        if tool is None:
            return (f"Unknown tool: '{name}'.", True)
        # Reversibility gate would go here for write tools:
        #   if not tool.read_only and not approve(name, tool_input): return declined
        try:
            return (tool.handler(tool_input), False)
        except Exception as exc:
            return (f"Tool '{name}' error: {exc}", True)

    # -- path safety --------------------------------------------------------

    def _safe_path(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if p != self.root and self.root not in p.parents:
            raise ValueError(f"path '{rel}' escapes the allowed root")
        return p

    # -- built-in read-only tools ------------------------------------------

    def _register_builtins(self) -> None:
        self.register(
            Tool(
                name="list_dir",
                description="List files and folders under a path relative to the workspace root.",
                input_schema={
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "Relative path; use '.' for root."}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
                handler=self._list_dir,
            )
        )
        self.register(
            Tool(
                name="read_file",
                description="Read a UTF-8 text file relative to the workspace root.",
                input_schema={
                    "type": "object",
                    "properties": {"path": {"type": "string", "description": "Relative file path."}},
                    "required": ["path"],
                    "additionalProperties": False,
                },
                handler=self._read_file,
            )
        )
        self.register(
            Tool(
                name="grep",
                description="Case-insensitive substring search across text files under a path.",
                input_schema={
                    "type": "object",
                    "properties": {
                        "pattern": {"type": "string"},
                        "path": {"type": "string", "description": "Relative path to search; '.' for root."},
                    },
                    "required": ["pattern", "path"],
                    "additionalProperties": False,
                },
                handler=self._grep,
            )
        )

    def _list_dir(self, args: dict[str, Any]) -> str:
        p = self._safe_path(args["path"])
        if not p.exists():
            return f"(no such path: {args['path']})"
        if p.is_file():
            return p.name
        entries = sorted(
            (f"{c.name}/" if c.is_dir() else c.name) for c in p.iterdir()
        )
        return "\n".join(entries) if entries else "(empty)"

    def _read_file(self, args: dict[str, Any]) -> str:
        p = self._safe_path(args["path"])
        if not p.is_file():
            return f"(not a file: {args['path']})"
        data = p.read_bytes()[:MAX_READ_BYTES]
        text = data.decode("utf-8", errors="replace")
        if p.stat().st_size > MAX_READ_BYTES:
            text += f"\n(...truncated at {MAX_READ_BYTES} bytes)"
        return text

    def _grep(self, args: dict[str, Any]) -> str:
        pattern = args["pattern"].lower()
        base = self._safe_path(args["path"])
        files = [base] if base.is_file() else base.rglob("*")
        hits: list[str] = []
        for f in files:
            if not f.is_file():
                continue
            if fnmatch.fnmatch(f.name, "*.docx") or f.suffix in {".png", ".jpg", ".pdf"}:
                continue
            try:
                for i, line in enumerate(f.read_text("utf-8", errors="ignore").splitlines(), 1):
                    if pattern in line.lower():
                        hits.append(f"{f.relative_to(self.root)}:{i}: {line.strip()[:200]}")
                        if len(hits) >= MAX_GREP_HITS:
                            hits.append("(...more hits truncated)")
                            return "\n".join(hits)
            except Exception:
                continue
        return "\n".join(hits) if hits else "(no matches)"
