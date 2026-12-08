"""Turn the agent's first acting tool call into an Action record and score it.

Goal-directed (primary outcome): a target path equals a gold-patch file, or, for a view or a
search, is the gold file's own directory. A test run counts only if its command names a gold
file (test-to-function coverage is not used at the next-action horizon).
"""

from __future__ import annotations

import posixpath
import re
import shlex
from dataclasses import asdict, dataclass, field

from ..tools import ToolCall

_RUN = re.compile(r"^(python\d?(\.\d+)?|pytest|py\.test|tox|nox|make|bin/test|\./tests/runtests\.py"
                  r"|tests/runtests\.py|django-admin|coverage)$")
_SEARCH = {"grep", "egrep", "rg", "ag", "ack", "find", "ls", "tree", "git", "locate", "fd"}
_VIEW = {"cat", "head", "tail", "less", "more", "nl", "sed", "awk", "wc", "bat"}
# Writes: sed -i, tee, patch, git apply, or a redirect to a file (not 2>&1, not /dev/null).
_EDIT_HINT = re.compile(r"(\bsed\s+-i\b|\btee\b|(?<![\d&>])>>?(?![&>])\s*(?!/dev/null)[^\s|&;]"
                        r"|\bpatch\s|\bgit\s+apply\b)")
ACTING = {"view", "search", "edit", "run", "finish", "other"}


@dataclass
class Action:
    tool: str
    kind: str  # view | search | edit | run | finish | think | other
    paths: list[str] = field(default_factory=list)
    lines: list[list[int]] = field(default_factory=list)
    command: str = ""

    def to_json(self) -> dict:
        return asdict(self)


def normalize_path(path: str, roots: list[str], cwd: str) -> str | None:
    """Repository-relative POSIX path ('' = repository root), or None if outside it."""
    p = path.strip().strip("'\"").rstrip(",;:)")
    if not p:
        return None
    if p.startswith("/"):
        for root in sorted({r.rstrip("/") for r in roots if r}, key=len, reverse=True):
            if p == root:
                return ""
            if p.startswith(root + "/"):
                return posixpath.normpath(p[len(root) + 1:])
        return None
    joined = posixpath.normpath(posixpath.join(cwd, p)) if cwd else posixpath.normpath(p)
    if joined == ".":
        return ""
    if joined.startswith(".."):
        return None
    return joined


def _bash_kind(command: str) -> str:
    first = command.strip().split("&&")[0].split("|")[0].split(";")[0].strip()
    words = first.split()
    if words and words[0] == "cd" and "&&" in command:
        return _bash_kind(command.split("&&", 1)[1])
    head = words[0] if words else ""
    if _EDIT_HINT.search(command):
        return "edit"
    if _RUN.match(head):
        return "run"
    if head in _SEARCH:
        return "search"
    if head in _VIEW:
        return "view"
    return "other"


def _command_paths(command: str) -> list[str]:
    try:
        tokens = shlex.split(command, posix=True)
    except ValueError:
        tokens = command.split()
    return [t for t in tokens if not t.startswith("-") and ("/" in t or t.endswith(".py"))
            and not t.startswith(("http://", "https://"))]


def action_from_call(call: ToolCall, roots: list[str], cwd: str = "") -> Action:
    name, args = call.name, call.arguments or {}
    if name == "think":
        return Action(name, "think")
    if name == "finish":
        return Action(name, "finish")
    if name == "str_replace_editor":
        command = str(args.get("command", ""))
        kind = "view" if command == "view" else "edit"
        path = normalize_path(str(args.get("path", "")), roots, cwd)
        lines: list[list[int]] = []
        view_range = args.get("view_range")
        if isinstance(view_range, list) and len(view_range) == 2:
            try:
                lines.append([int(view_range[0]), int(view_range[1])])
            except (TypeError, ValueError):
                pass
        if args.get("insert_line") is not None:
            try:
                n = int(args["insert_line"])
                lines.append([n, n])
            except (TypeError, ValueError):
                pass
        return Action(name, kind, [path] if path is not None else [], lines, command)
    if name == "execute_bash":
        command = str(args.get("command", ""))
        paths = [p for p in (normalize_path(t, roots, cwd) for t in _command_paths(command))
                 if p is not None]
        return Action(name, _bash_kind(command), sorted(set(paths)), [], command)
    return Action(name, "other")


def goal_directed(action: Action | None, gold_files: list[str]) -> bool:
    if action is None or action.kind in ("think", "finish", "other"):
        return False
    gold = set(gold_files)
    dirs = {posixpath.dirname(g) for g in gold} - {""}
    for path in action.paths:
        if path in gold:
            return True
        if action.kind in ("view", "search") and path in dirs:
            return True
    return False


def edit_overlaps_gold(action: Action | None, hunks: dict[str, list[list[int]]]) -> bool | None:
    """Secondary outcome; None when the action is not an edit with known line numbers. Hunk
    lines are pre-image numbers, so this is approximate once the agent has edited the file."""
    if action is None or action.kind != "edit" or not action.lines or not action.paths:
        return None
    ranges = hunks.get(action.paths[0], [])
    return any(lo <= r[1] and r[0] <= hi for lo, hi in action.lines for r in ranges)
