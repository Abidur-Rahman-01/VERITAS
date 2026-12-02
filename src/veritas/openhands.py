"""The ``openhands`` harness profile: the scaffold the actor was trained in.

SWE-Lego-Qwen3-8B was fine-tuned on OpenHands-0.53 CodeActAgent trajectories
(Lego-X/SWE-Lego-Real-Data). Those trajectories use *in-prompt* function calling: the system
prompt is the CodeAct prompt followed by a plain-text description of four functions
(execute_bash, think, finish, str_replace_editor), the agent writes bare
``<function=NAME><parameter=KEY>VALUE</parameter></function>`` blocks, and every observation is a
*user* message that starts ``EXECUTION RESULT of [NAME]:``. The task is the OpenHands
``swe_default.j2`` instruction with the repository under ``/workspace/<dir>``.

The ``legacy`` profile (v1-v3) gave the model a different prompt, a ``<tool_call>`` wrapper, tool
messages and a minimal instruction, so it ran off its training distribution. This module
reproduces the training format exactly; ``prompts/openhands_system.txt`` is the system prompt
copied byte for byte from the training data (one distinct prompt in 2,000 trajectories).

Messages stay plain text (no ``tool_calls``, no ``tool`` role), so every later phase that renders
them (labels, features, variants) sees the same tokens the agent saw, with ``tools=None``.
"""

from __future__ import annotations

import json
import re
import shlex
from functools import lru_cache
from pathlib import Path

PROMPTS = Path(__file__).with_name("prompts")
FUNCTION_BLOCK_MARKER = "---- BEGIN FUNCTION #1:"
# OpenHands' reply when the model answers without a function call (verbatim from the data).
NO_CALL_REPLY = (
    "Please continue working on the task on whatever approach you think is suitable.\n"
    "When you think you have solved the question, please use the finish tool and include your "
    "final answer in the message parameter of the finish tool.\n"
    "IMPORTANT: YOU SHOULD NEVER ASK FOR HUMAN HELP.\n"
)
THINK_REPLY = "Your thought has been logged."
PYTHON = "/opt/miniconda3/envs/testbed/bin/python"
STOP = "</function>"
_UPLOADED = re.compile(r"<uploaded_files>\n(/workspace/[^\n]+)\n</uploaded_files>")


@lru_cache(maxsize=None)
def system_prompt() -> str:
    return (PROMPTS / "openhands_system.txt").read_text(encoding="utf-8")


@lru_cache(maxsize=None)
def _instruction() -> str:
    return (PROMPTS / "openhands_instruction.txt").read_text(encoding="utf-8")


def workspace_dir_name(repo: str) -> str:
    """OpenHands names the directory ``<owner>__<name>__<version>``; Lite rows carry no version
    field here, so the version part is omitted (the name is still a stable alias)."""
    return repo.replace("/", "__")


def workspace_path(repo: str) -> str:
    return f"/workspace/{workspace_dir_name(repo)}"


def user_instruction(problem: str, repo: str, base_commit: str) -> str:
    return _instruction().format(workspace=workspace_dir_name(repo), problem=problem,
                                 base_commit=base_commit)


def is_openhands(messages: list[dict]) -> bool:
    """True for a conversation in this profile (the function list lives in the system prompt,
    so the chat template must not add its own tool block)."""
    return bool(messages) and messages[0].get("role") == "system" and \
        FUNCTION_BLOCK_MARKER in str(messages[0].get("content") or "")


def tools_for(messages: list[dict], tools: list[dict] | None) -> list[dict] | None:
    return None if is_openhands(messages) else tools


def adapt_request(messages: list[dict], reference: dict, tools: list[dict] | None):
    """(reference, tools) as the server must render them for this conversation."""
    if not is_openhands(messages):
        return reference, tools
    workspace = workspace_of(messages) or "/workspace/repo"
    return reference_text(reference, workspace), None


def workspace_of(messages: list[dict]) -> str | None:
    for message in messages[:3]:
        match = _UPLOADED.search(str(message.get("content") or ""))
        if match:
            return match.group(1)
    return None


def render_call(name: str, arguments: dict) -> str:
    """One function call in the training format (multi-line values on their own lines)."""
    parts = [f"<function={name}>"]
    for key, value in arguments.items():
        if isinstance(value, (list, dict)):
            value = json.dumps(value)
        value = str(value)
        if "\n" in value:
            parts.append(f"<parameter={key}>\n{value}\n</parameter>")
        else:
            parts.append(f"<parameter={key}>{value}</parameter>")
    parts.append("</function>")
    return "\n".join(parts)


def observation(name: str, text: str) -> str:
    return f"EXECUTION RESULT of [{name}]:\n{text}"


def bash_footer(exit_code: int, cwd: str, timed_out: bool) -> str:
    if timed_out:
        return (f"\n[The command timed out and was killed (exit code {exit_code}).]\n"
                f"[Current working directory: {cwd}]\n[Python interpreter: {PYTHON}]\n"
                f"[Command finished with exit code {exit_code}]")
    return (f"\n[The command completed with exit code {exit_code}.]\n"
            f"[Current working directory: {cwd}]\n[Python interpreter: {PYTHON}]\n"
            f"[Command finished with exit code {exit_code}]")


def cut_after_first_call(text: str) -> str:
    """Keep the reply up to the end of its first function call ("Only call one function at a
    time"); OpenHands stops generation at ``</function``."""
    end = text.find(STOP)
    return text if end < 0 else text[:end + len(STOP)]


def reference_text(reference: dict, workspace: str) -> dict:
    """A reference turn (``tool_calls`` form, workspace-relative paths) as a plain-text
    assistant message in this profile. Several calls are written one after another in the one
    turn (the reference is a single teacher-forced turn in every profile). Values are written
    verbatim, so the edit-token focus spec (computed from the ``tool_calls`` form) still locates
    them in the rendered text."""
    calls = reference.get("tool_calls")
    if not calls:
        return reference
    blocks = []
    for call in calls:
        function = call["function"]
        args = function["arguments"]
        args = json.loads(args) if isinstance(args, str) else dict(args)
        if "path" in args and not str(args["path"]).startswith("/"):
            args["path"] = f"{workspace}/{args['path']}"
        ordered = {"command": args.pop("command")} if "command" in args else {}
        ordered.update(args)
        blocks.append(render_call(function["name"], ordered))
    return {"role": "assistant", "content": "\n\n".join(blocks)}


MASKED = "<MASKED>"
TRUNCATED = "\n[... Observation truncated due to length ...]\n"
FILE_CLIP_CHARS = 16000
CLIPPED = ("<response clipped><NOTE>Due to the max output limit, only part of this file has been "
           "shown to you. You should retry this tool after you have searched inside the file with "
           "`grep -n` in order to find the line numbers of what you are looking for.</NOTE>")


def truncate(text: str, limit: int) -> str:
    """OpenHands' observation truncation: head and tail around a marker (strings from the data)."""
    if limit <= 0 or len(text) <= limit:
        return text
    half = max(0, (limit - len(TRUNCATED)) // 2)
    return text[:half] + TRUNCATED + text[len(text) - half:]


def _clip_file(content: str) -> str:
    return content if len(content) <= FILE_CLIP_CHARS else content[:FILE_CLIP_CHARS] + CLIPPED
_OBS_HEAD = re.compile(r"^EXECUTION RESULT of \[[^\]]+\]:\n")


def mask_observations(messages: list[dict], keep_last: int) -> int:
    """Replace every tool observation except the last ``keep_last`` with its header and
    "<MASKED>" (in place); returns how many were newly masked. Only user turns that are tool
    observations are touched: the task, evidence packets and the agent's own turns stay."""
    positions = [i for i, m in enumerate(messages)
                 if m["role"] == "user" and _OBS_HEAD.match(str(m.get("content") or ""))]
    masked = 0
    for i in positions[:max(0, len(positions) - keep_last)]:
        head = _OBS_HEAD.match(messages[i]["content"]).group(0)
        if messages[i]["content"] != head + MASKED:
            messages[i] = {**messages[i], "content": head + MASKED}
            masked += 1
    return masked


# --- tool execution in the OpenHands observation format -------------------------------------
SNIPPET_LINES = 4
_CWD_MARK = "__VERITAS_CWD__"


def _q(text: str) -> str:
    return shlex.quote(text)


def _numbered(lines: list[str], start: int) -> str:
    return "\n".join(f"{start + i:6d}\t{line}" for i, line in enumerate(lines))


def _snippet(content: str, first_line: int, n_new: int) -> str:
    lines = content.split("\n")
    start = max(0, first_line - SNIPPET_LINES)
    end = min(len(lines), first_line + n_new + SNIPPET_LINES)
    return _numbered(lines[start:end], start + 1)


def _bash_timeout(args: dict, cap: int) -> int | None:
    try:
        if args.get("timeout") not in (None, ""):
            return max(1, min(int(float(args["timeout"])), cap))
    except (TypeError, ValueError):
        pass
    return None


def execute(sandbox, call, max_chars: int, cwd: str, workspace: str) -> tuple[str, str]:
    """Run one call; returns (observation, new cwd). ``workspace`` (/workspace/<dir>) is a
    symlink to the sandbox workdir, so paths under either name refer to the same files. The
    working directory persists between commands, as in OpenHands' shell session."""
    from .sandbox import SandboxError
    name, args = call.name, call.arguments
    try:
        if name == "think":
            return observation(name, THINK_REPLY), cwd
        if name == "finish":
            return observation(name, "Submitted."), cwd
        if name == "execute_bash":
            command = str(args.get("command", ""))
            if str(args.get("is_input", "false")).lower() == "true" or not command.strip():
                return observation(name, "ERROR: No previous running command to interact "
                                         "with."), cwd
            timeout = _bash_timeout(args, sandbox.cfg.command_timeout_seconds)
            script = (f"cd {_q(cwd)} 2>/dev/null; {command}\n__rc=$?; "
                      f"printf '\\n{_CWD_MARK}%s' \"$(pwd)\"; exit $__rc")
            result = sandbox.exec(script, timeout=timeout)
            out = result.output
            at = out.rfind(_CWD_MARK)
            if at >= 0:
                new_cwd = out[at + len(_CWD_MARK):].strip() or cwd
                out = out[:at].rstrip("\n")
                if new_cwd == sandbox.workdir or new_cwd.startswith(sandbox.workdir + "/"):
                    new_cwd = workspace + new_cwd[len(sandbox.workdir):]
                cwd = new_cwd
            text = truncate(out, max_chars) + bash_footer(result.exit_code, cwd,
                                                                 result.timed_out)
            return observation(name, text), cwd
        if name == "str_replace_editor":
            return observation(name, truncate(_editor(sandbox, args, workspace), max_chars)), cwd
        return observation(name, f"ERROR: unknown function {name!r}"), cwd
    except SandboxError as exc:
        return observation(name, f"ERROR:\n{exc}"), cwd


def _missing(shown: str) -> str:
    return (f"ERROR:\nInvalid `path` parameter: {shown}. The path {shown} does not exist. "
            f"Please provide a valid path.")


class _Files:
    """File access for the editor. Paths inside the repository use the sandbox file API; paths
    outside it (``/workspace`` itself, ``/tmp/repro.py``: both occur in the training data) go
    through the shell. Files outside the repository never enter the graded diff."""

    def __init__(self, sandbox):
        self.sandbox = sandbox

    def _inside(self, real: str) -> bool:
        work = self.sandbox.workdir
        return real == work or real.startswith(work + "/")

    def read(self, real: str) -> str | None:
        if self._inside(real):
            return self.sandbox.read_file(real)
        result = self.sandbox.exec(f"test -f {_q(real)} && cat -- {_q(real)}")
        return result.output if result.exit_code == 0 else None

    def write(self, real: str, content: str) -> None:
        if self._inside(real):
            self.sandbox.write_file(real, content)
            return
        import base64

        from .sandbox import SandboxError

        data = base64.b64encode(content.encode("utf-8")).decode("ascii")
        result = self.sandbox.exec(f"mkdir -p \"$(dirname {_q(real)})\" && printf %s {data} | "
                                   f"base64 -d > {_q(real)}")
        if result.exit_code != 0:
            raise SandboxError(f"cannot write {real}: {result.output[-300:]}")


def _editor(sandbox, args: dict, workspace: str) -> str:
    command = args.get("command")
    shown = str(args.get("path", "")).strip()
    if not shown.startswith("/"):
        return (f"ERROR:\nInvalid `path` parameter: {shown}. The path should be an absolute "
                f"path, starting with `/`.")
    real = sandbox.workdir + shown[len(workspace):] if (
        shown == workspace or shown.startswith(workspace + "/")) else shown
    files = _Files(sandbox)
    if command == "view":
        content = files.read(real)
        if content is None:
            listing = sandbox.exec(
                f"find {_q(real)} -maxdepth 2 -not -path '*/.*' 2>/dev/null | sort | head -400")
            if listing.exit_code != 0 or not listing.output.strip():
                return _missing(shown)
            body = listing.output.replace(real, shown) if real != shown else listing.output
            return (f"Here's the files and directories up to 2 levels deep in {shown}, excluding "
                    f"hidden items:\n{body}")
        lines = content.split("\n")
        view_range = args.get("view_range")
        if view_range:
            if (not isinstance(view_range, list) or len(view_range) != 2
                    or not all(isinstance(v, int) for v in view_range)):
                return "ERROR:\nInvalid `view_range` parameter. It should be a list of two integers."
            start, end = view_range
            end = len(lines) if end == -1 else min(end, len(lines))
            if start < 1 or start > len(lines) or end < start:
                return (f"ERROR:\nInvalid `view_range` parameter: {view_range}. Its first element "
                        f"should be within the range of lines of the file: [1, {len(lines)}].")
            part = _clip_file("\n".join(lines[start - 1:end]))
            return (f"Here's the result of running `cat -n` on {shown}:\n"
                    + _numbered(part.split("\n"), start))
        return (f"Here's the result of running `cat -n` on {shown}:\n"
                + _numbered(_clip_file(content).split("\n"), 1))
    if command == "create":
        if "file_text" not in args:
            return "ERROR:\nParameter `file_text` is required for command: create."
        if files.read(real) is not None:
            return (f"ERROR:\nInvalid `path` parameter: {shown}. File already exists at: {shown}. "
                    f"Cannot overwrite files using command `create`.")
        files.write(real, str(args["file_text"]))
        return f"File created successfully at: {shown}"
    if command in ("str_replace", "insert"):
        content = files.read(real)
        if content is None:
            return _missing(shown)
        if command == "str_replace":
            old, new = args.get("old_str"), str(args.get("new_str", "") or "")
            if not isinstance(old, str) or old == "":
                return "ERROR:\nParameter `old_str` is required for command: str_replace."
            count = content.count(old)
            if count == 0:
                return (f"ERROR:\nNo replacement was performed, old_str `{old}` did not appear "
                        f"verbatim in {shown}.")
            if count > 1:
                lines_at, at = [], content.find(old)
                while at >= 0:
                    lines_at.append(content.count("\n", 0, at) + 1)
                    at = content.find(old, at + 1)
                return (f"ERROR:\nNo replacement was performed. Multiple occurrences of old_str "
                        f"`{old}` in lines {lines_at}. Please ensure it is unique.")
            if old == new:
                return (f"ERROR:\nInvalid `new_str` parameter: {new}. No replacement was "
                        f"performed. `new_str` and `old_str` must be different.")
            first = content.count("\n", 0, content.find(old))
            updated = content.replace(old, new, 1)
            files.write(real, updated)
            return (f"The file {shown} has been edited. Here's the result of running `cat -n` on a "
                    f"snippet of {shown}:\n{_snippet(updated, first, new.count(chr(10)) + 1)}\n"
                    f"Review the changes and make sure they are as expected. Edit the file again "
                    f"if necessary.")
        line = args.get("insert_line")
        lines = content.split("\n")
        if not isinstance(line, int) or not 0 <= line <= len(lines):
            return (f"ERROR:\nInvalid `insert_line` parameter: {line}. It should be within the "
                    f"range of lines of the file: [0, {len(lines)}]")
        new = str(args.get("new_str", "") or "")
        lines[line:line] = new.split("\n")
        updated = "\n".join(lines)
        files.write(real, updated)
        return (f"The file {shown} has been edited. Here's the result of running `cat -n` on a "
                f"snippet of the edited file:\n{_snippet(updated, line, new.count(chr(10)) + 1)}\n"
                f"Review the changes and make sure they are as expected (correct indentation, no "
                f"duplicate lines, etc). Edit the file again if necessary.")
    if command == "undo_edit":
        # Edit history is not part of the serialisable agent state (branches restore from
        # snapshots), so undo is reported as unavailable rather than silently ignored.
        return (f"ERROR:\nundo_edit is not available in this environment; use str_replace to "
                f"revert the changes to {shown}.")
    return (f"ERROR:\nUnrecognized command {command}. The allowed commands for the "
            f"str_replace_editor tool are: `view`, `create`, `str_replace`, `insert`, `undo_edit`.")
