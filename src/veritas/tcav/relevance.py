"""Outcome plane: which files and functions are relevant to the bug at a checkpoint.

Relevant = touched by the gold patch, or executed by the FAIL_TO_PASS tests (call-level trace
in the restored sandbox, with the test patch applied). Nothing here may reach a runtime
component; only twins, the ladder and the analysis read it.
"""

from __future__ import annotations

import ast
import json
import re
import shlex

from ..sandbox import Sandbox
from ..tasks import Task, is_test_path, patch_files

_FILE_HEADER = re.compile(r"^diff --git a/(\S+) b/(\S+)$")
_HUNK = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_DJANGO_ID = re.compile(r"^(\w+) \(([\w.]+)\)$")

# Runs inside the task image with its own interpreter (may be Python 3.6): keep it plain.
COVERAGE_SCRIPT = r'''
import json, os, sys, threading
root = os.getcwd()
hits = {}
def tracer(frame, event, arg):
    if event == "call":
        path = frame.f_code.co_filename
        if path.startswith(root + os.sep) and "site-packages" not in path:
            name = getattr(frame.f_code, "co_qualname", frame.f_code.co_name)
            hits.setdefault(os.path.relpath(path, root), set()).add(name)
    return None
mode, ids = sys.argv[1], sys.argv[2:]
sys.settrace(tracer)
threading.settrace(tracer)
code = None
try:
    if mode == "pytest":
        import pytest
        code = pytest.main(["-q", "-p", "no:cacheprovider", "--tb=no"] + ids)
    else:
        import runpy
        sys.argv = ["tests/runtests.py", "--settings=test_sqlite", "--parallel", "1"] + ids
        sys.path.insert(0, os.path.join(root, "tests"))
        try:
            runpy.run_path("tests/runtests.py", run_name="__main__")
        except SystemExit as exc:
            code = exc.code
finally:
    sys.settrace(None)
    threading.settrace(None)
with open(".tcav_coverage.json", "w") as handle:
    json.dump({"exit": str(code), "hits": {k: sorted(v) for k, v in hits.items()}}, handle)
'''


def gold_hunks(patch: str) -> dict[str, list[tuple[int, int]]]:
    """Changed lines per file, as line numbers in the pre-image ('-' lines; an insertion is
    attributed to the pre-image line above it). New files map to an empty list."""
    out: dict[str, list[tuple[int, int]]] = {}
    current: str | None = None
    old = 0
    lines: list[int] = []

    def flush():
        if current is not None:
            out[current] = _ranges(lines)

    for line in patch.splitlines():
        header = _FILE_HEADER.match(line)
        if header:
            flush()
            current, lines, old = header.group(2), [], 0
            continue
        hunk = _HUNK.match(line)
        if hunk:
            old = int(hunk.group(1))
            continue
        if current is None or old == 0 or line.startswith(("---", "+++")):
            continue
        if line.startswith("-"):
            lines.append(old)
            old += 1
        elif line.startswith("+"):
            lines.append(max(old - 1, 1))
        elif line.startswith(" ") or line == "":
            old += 1
    flush()
    return out


def _ranges(lines: list[int]) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    for n in sorted(set(lines)):
        if ranges and n == ranges[-1][1] + 1:
            ranges[-1] = (ranges[-1][0], n)
        else:
            ranges.append((n, n))
    return ranges


def python_functions(source: str) -> list[tuple[str, int, int]]:
    """(qualified name, first line, last line) of every function and method; [] if unparsable."""
    try:
        tree = ast.parse(source)
    except (SyntaxError, ValueError):
        return []
    found: list[tuple[str, int, int]] = []

    def visit(node, prefix: str):
        for child in ast.iter_child_nodes(node):
            if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                name = prefix + child.name
                start = min([child.lineno] + [d.lineno for d in child.decorator_list])
                found.append((name, start, child.end_lineno or child.lineno))
                visit(child, name + ".")
            elif isinstance(child, ast.ClassDef):
                visit(child, prefix + child.name + ".")

    visit(tree, "")
    return found


def gold_functions(source: str, ranges: list[tuple[int, int]]) -> list[str]:
    """Innermost functions whose span overlaps a changed range, in order of first change."""
    functions = python_functions(source)
    out: list[str] = []
    for lo, hi in ranges:
        hits = [f for f in functions if f[1] <= hi and lo <= f[2]]
        if not hits:
            continue
        innermost = min(hits, key=lambda f: f[2] - f[1])
        if innermost[0] not in out:
            out.append(innermost[0])
    return out


def test_mode(ids: list[str]) -> tuple[str, list[str]] | None:
    """('pytest' | 'django', runner arguments) for these test ids, or None if unsupported."""
    if ids and all("::" in t or t.endswith(".py") for t in ids):
        return "pytest", list(ids)
    if ids and all(_DJANGO_ID.match(t) for t in ids):
        return "django", [f"{m.group(2)}.{m.group(1)}" for m in map(_DJANGO_ID.match, ids)]
    return None


def trace_tests(sandbox: Sandbox, ids: list[str], timeout: int) -> tuple[str, dict[str, list[str]]]:
    """Run tests under a call-level trace. Returns (status, {non-test file: [function names]}).
    Leaves the trace files out of the tree (callers restore the tree if tests write files)."""
    mode = test_mode(ids)
    if mode is None:
        return "failed: unsupported test id format", {}
    sandbox.write_file(".tcav_cov.py", COVERAGE_SCRIPT)
    result = sandbox.exec("python .tcav_cov.py " + " ".join(shlex.quote(a) for a in
                                                            [mode[0], *mode[1]]),
                          timeout=timeout)
    raw = sandbox.read_file(".tcav_coverage.json")
    sandbox.exec("rm -f .tcav_cov.py .tcav_coverage.json")
    if raw is None:
        return f"failed: trace produced no output (exit {result.exit_code})", {}
    hits = json.loads(raw)["hits"]
    return "ok", {f: names for f, names in hits.items() if not is_test_path(f)}


def _coverage(sandbox: Sandbox, task: Task, timeout: int) -> tuple[str, dict[str, list[str]]]:
    ids = list(task.fail_to_pass)
    if not ids:
        return "failed: no FAIL_TO_PASS tests", {}
    if test_mode(ids) is None:
        return "failed: unsupported test id format", {}
    applied = sandbox.apply_patch(task.test_patch, "tcav_tests")
    if applied.exit_code != 0:
        return "failed: test patch does not apply", {}
    return trace_tests(sandbox, ids, timeout)


def touches_gold(hits: dict[str, list[str]], rel: dict) -> bool:
    """True if a trace executed any gold function (matched by file and last name component)."""
    for path, names in rel["functions"].items():
        gold = {q.rsplit(".", 1)[-1] for q in names}
        if gold & {n.rsplit(".", 1)[-1] for n in hits.get(path, [])}:
            return True
    return False


def compute_relevance(sandbox: Sandbox, task: Task, coverage: bool, timeout: int) -> dict:
    """Relevance record for the workspace's current tree. Runs the coverage trace last: it
    applies the test patch, so the sandbox must not be reused afterwards."""
    listing = sandbox.git("ls-files -- '*.py'")
    repo_files = sorted(p for p in listing.output.splitlines()
                        if p.strip() and p.endswith(".py") and not is_test_path(p))
    hunks = gold_hunks(task.gold_patch)
    files = [f for f in patch_files(task.gold_patch) if not is_test_path(f)]
    functions: dict[str, list[str]] = {}
    for path in files:
        base = sandbox.git(f"show HEAD:{shlex.quote(path)}")
        if base.exit_code == 0 and path.endswith(".py"):
            functions[path] = gold_functions(base.output, hunks.get(path, []))
    status, covered = "disabled", {}
    if coverage:
        status, covered = _coverage(sandbox, task, timeout)
    return {
        "task_id": task.instance_id, "files": files, "functions": functions,
        "hunks": {k: [list(r) for r in v] for k, v in hunks.items()},
        "covered_files": sorted(covered), "covered_functions": covered,
        "coverage_status": status, "repo_files": repo_files,
        "fail_to_pass": list(task.fail_to_pass),
    }


def relevant_files(rel: dict) -> set[str]:
    return set(rel["files"]) | set(rel["covered_files"])


def relevant_function_names(rel: dict) -> set[str]:
    """Last name components of gold and covered functions (for location choice)."""
    names = {q.rsplit(".", 1)[-1] for qs in rel["functions"].values() for q in qs}
    names |= {q.rsplit(".", 1)[-1] for qs in rel["covered_functions"].values() for q in qs}
    return names


def leak_identifiers(rel: dict) -> set[str]:
    """What a twin must never name: gold file paths and basenames, gold functions. Covered
    functions are left out on purpose: they include generic names (``get``, ``save``)."""
    out: set[str] = set()
    for path in rel["files"]:
        out.add(path)
        out.add(path.rsplit("/", 1)[-1])
    for names in rel["functions"].values():
        for q in names:
            out.add(q)
            last = q.rsplit(".", 1)[-1]
            if not (last.startswith("__") and last.endswith("__")) and len(last) >= 3:
                out.add(last)
    return out
