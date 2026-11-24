"""Official SWE-bench test-log grading for datasets that ship their own eval script.

SWE-bench Lite (``SWE-bench/SWE-bench_Lite``) carries, per instance, the official ``eval_script``
(environment setup, test-file reset, test patch, test command between output markers) and the
name of the ``log_parser`` that turns that command's output into per-test statuses. Django uses
``runtests.py`` and SymPy ``bin/test``, so their FAIL_TO_PASS/PASS_TO_PASS ids are not pytest node
ids; running the official script and parser is the only way to grade them faithfully.

The parsers and the log-validity rules below are vendored from the ``swebench`` package, version
5.0.2 (``swebench/harness/log_parsers/python.py`` and ``swebench/harness/grading.py``; MIT License,
Copyright (c) 2023 Carlos E Jimenez, John Yang, Alexander Wettig, Shunyu Yao, Kexin Pei, Ofir Press,
Karthik R Narasimhan). Only the Python parsers are kept; behaviour is unchanged so grades match
the official harness. Vendoring avoids the package's heavy runtime dependencies (modal, datasets,
docker SDK).
"""

from __future__ import annotations

import re
from typing import Callable

FAILED, PASSED, SKIPPED, ERROR, XFAIL = "FAILED", "PASSED", "SKIPPED", "ERROR", "XFAIL"
STATUSES = (FAILED, PASSED, SKIPPED, ERROR, XFAIL)

APPLY_PATCH_FAIL = ">>>>> Patch Apply Failed"
RESET_FAILED = ">>>>> Reset Failed"
TESTS_ERROR = ">>>>> Tests Errored"
TESTS_TIMEOUT = ">>>>> Tests Timed Out"
START_TEST_OUTPUT = ">>>>> Start Test Output"
END_TEST_OUTPUT = ">>>>> End Test Output"
TEST_EXIT_CODE = ">>>>> Test Exit Code"
TEST_EXIT_CODE_VAR = "SWEBENCH_TEST_EXIT_CODE"
TEST_EXIT_CODE_RE = re.compile(rf"{re.escape(TEST_EXIT_CODE)}:\s*(-?\d+)")

_SKIP_SUMMARY_COUNT = re.compile(r"^\[\d+\]$")


def _is_skip_summary(status: str, name: str) -> bool:
    return status == SKIPPED and bool(_SKIP_SUMMARY_COUNT.match(name))


# --- parsers (swebench 5.0.2, harness/log_parsers/python.py) ------------------------------------
def parse_log_pytest(log: str) -> dict[str, str]:
    status_map = {}
    for line in log.split("\n"):
        if any(line.startswith(x) for x in STATUSES):
            if line.startswith(FAILED):
                line = line.replace(" - ", " ")
            case = line.split()
            if len(case) <= 1 or _is_skip_summary(case[0], case[1]):
                continue
            status_map[case[1]] = case[0]
    return status_map


def parse_log_pytest_options(log: str) -> dict[str, str]:
    option_pattern = re.compile(r"(.*?)\[(.*)\]")
    status_map = {}
    for line in log.split("\n"):
        if any(line.startswith(x) for x in STATUSES):
            if line.startswith(FAILED):
                line = line.replace(" - ", " ")
            case = line.split()
            if len(case) <= 1 or _is_skip_summary(case[0], case[1]):
                continue
            has_option = option_pattern.search(case[1])
            if has_option:
                main, option = has_option.groups()
                if option.startswith("/") and not option.startswith("//") and "*" not in option:
                    option = "/" + option.split("/")[-1]
                name = f"{main}[{option}]"
            else:
                name = case[1]
            status_map[name] = case[0]
    return status_map


def parse_log_django(log: str) -> dict[str, str]:
    status_map = {}
    prev_test = None
    for line in log.split("\n"):
        line = line.strip()
        if "--version is equivalent to version" in line:
            status_map["--version is equivalent to version"] = PASSED
        if " ... " in line:
            prev_test = line.split(" ... ")[0]
        for suffix in (" ... ok", " ... OK", " ...  OK"):
            if line.endswith(suffix):
                if line.strip().startswith(
                    "Applying sites.0002_alter_domain_unique...test_no_migrations"
                ):
                    line = line.split("...", 1)[-1].strip()
                status_map[line.rsplit(suffix, 1)[0]] = PASSED
                break
        if " ... skipped" in line:
            status_map[line.split(" ... skipped")[0]] = SKIPPED
        if line.endswith(" ... FAIL"):
            status_map[line.split(" ... FAIL")[0]] = FAILED
        if line.startswith("FAIL:"):
            status_map[line.split()[1].strip()] = FAILED
        if line.endswith(" ... ERROR"):
            status_map[line.split(" ... ERROR")[0]] = ERROR
        if line.startswith("ERROR:"):
            status_map[line.split()[1].strip()] = ERROR
        if line.lstrip().startswith("ok") and prev_test is not None:
            status_map[prev_test] = PASSED
    patterns = [
        r"^(.*?)\s\.\.\.\sTesting\ against\ Django\ installed\ in\ ((?s:.*?))\ silenced\)\.\nok$",
        r"^(.*?)\s\.\.\.\sInternal\ Server\ Error:\ \/(.*)\/\nok$",
        r"^(.*?)\s\.\.\.\sSystem check identified no issues \(0 silenced\)\nok$",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, log, re.MULTILINE):
            status_map[match.group(1)] = PASSED
    return status_map


def parse_log_pytest_v2(log: str) -> dict[str, str]:
    status_map = {}
    escapes = "".join(chr(char) for char in range(1, 32))
    translator = str.maketrans("", "", escapes)
    for line in log.split("\n"):
        line = re.sub(r"\[(\d+)m", "", line).translate(translator)
        if any(line.startswith(x) for x in STATUSES):
            if line.startswith(FAILED):
                line = line.split(" - ", 1)[0]
            case = line.split()
            if len(case) >= 2 and not _is_skip_summary(case[0], case[1]):
                status_map[" ".join(case[1:])] = case[0]
        elif any(line.endswith(x) for x in STATUSES):
            case = line.split()
            if len(case) >= 2:
                status_map[" ".join(case[:-1])] = case[-1]
    return status_map


def parse_log_seaborn(log: str) -> dict[str, str]:
    status_map = {}
    for line in log.split("\n"):
        parts = line.split()
        if len(parts) < 2:
            continue
        if line.startswith(FAILED):
            status_map[parts[1]] = FAILED
        elif f" {PASSED} " in line:
            if parts[1] == PASSED:
                status_map[parts[0]] = PASSED
        elif line.startswith(PASSED):
            status_map[parts[1]] = PASSED
    return status_map


def parse_log_sympy(log: str) -> dict[str, str]:
    status_map = {}
    for match in re.findall(r"(_*) (.*)\.py:(.*) (_*)", log):
        status_map[f"{match[1]}.py:{match[2]}"] = FAILED
    for line in log.split("\n"):
        line = line.strip()
        if line.startswith("test_"):
            if line.endswith(" E"):
                status_map[line.split()[0]] = ERROR
            if line.endswith(" F"):
                status_map[line.split()[0]] = FAILED
            if line.endswith(" ok"):
                status_map[line.split()[0]] = PASSED
    return status_map


def parse_log_matplotlib(log: str) -> dict[str, str]:
    status_map = {}
    for line in log.split("\n"):
        line = line.replace("MouseButton.LEFT", "1").replace("MouseButton.RIGHT", "3")
        if any(line.startswith(x) for x in STATUSES):
            if line.startswith(FAILED):
                line = line.replace(" - ", " ")
            case = line.split()
            if len(case) <= 1 or _is_skip_summary(case[0], case[1]):
                continue
            status_map[case[1]] = case[0]
    return status_map


PARSERS: dict[str, Callable[[str], dict[str, str]]] = {
    "parse_log_pytest": parse_log_pytest,
    "parse_log_pytest_options": parse_log_pytest_options,
    "parse_log_django": parse_log_django,
    "parse_log_pytest_v2": parse_log_pytest_v2,
    "parse_log_seaborn": parse_log_seaborn,
    "parse_log_sympy": parse_log_sympy,
    "parse_log_matplotlib": parse_log_matplotlib,
    "parse_log_astroid": parse_log_pytest,
    "parse_log_flask": parse_log_pytest,
    "parse_log_marshmallow": parse_log_pytest,
    "parse_log_pvlib": parse_log_pytest,
    "parse_log_pyvista": parse_log_pytest,
    "parse_log_sqlfluff": parse_log_pytest,
    "parse_log_xarray": parse_log_pytest,
    "parse_log_pydicom": parse_log_pytest_options,
    "parse_log_requests": parse_log_pytest_options,
    "parse_log_pylint": parse_log_pytest_options,
    "parse_log_astropy": parse_log_pytest_v2,
    "parse_log_scikit": parse_log_pytest_v2,
    "parse_log_sphinx": parse_log_pytest_v2,
}


# --- eval script and log validity (swebench 5.0.2, harness/utils.py and grading.py) -------------
def prepare_eval_script(script: str, base_commit: str) -> str:
    """The official script, adapted to a VERITAS workspace and with the test exit code recorded.

    VERITAS workspaces replace the repository history by a single ``base`` commit whose tree is
    the task's base commit, so references to the base commit hash become ``HEAD`` (the hash no
    longer exists). The test command's exit status is echoed after the end marker, as
    ``swebench.harness.utils.record_test_exit_code`` does.
    """
    script = script.replace(base_commit, "HEAD")
    lines = script.split("\n")
    for i, line in enumerate(lines):
        if END_TEST_OUTPUT in line:
            lines = [*lines[:i], f"{TEST_EXIT_CODE_VAR}=$?", line,
                     f'echo "{TEST_EXIT_CODE}: ${TEST_EXIT_CODE_VAR}"', *lines[i + 1:]]
            break
    return "\n".join(lines)


SUITE_RAN = re.compile(
    r"Executed [1-9]\d* of \d+"
    r"|TOTAL: [1-9]\d* (?:SUCCESS|FAILED)"
    r"|[1-9]\d* passing"
    r"|Tests:\s+[1-9]\d*"
    r"|Test Suites:\s+(?:\d+ \w+, )*[1-9]\d* total"
    r"|^# tests [1-9]\d*"
    r"|[1-9]\d* specs?, \d+ failures?"
    r"|': ok$",
    re.M,
)


def status_map_from_log(content: str, parser_name: str) -> tuple[dict[str, str], bool]:
    """``get_logs_eval``: (status map, log valid). An invalid log grades as not resolved."""
    parser = PARSERS[parser_name]
    if any(code in content for code in (APPLY_PATCH_FAIL, RESET_FAILED, TESTS_ERROR,
                                        TESTS_TIMEOUT)):
        return {}, False
    if not (START_TEST_OUTPUT in content and END_TEST_OUTPUT in content):
        return {}, False
    sliced = content.split(START_TEST_OUTPUT)[1].split(END_TEST_OUTPUT)[0]
    status_map = parser(sliced) or parser(content)
    if not status_map and not SUITE_RAN.search(content):
        return {}, False
    match = TEST_EXIT_CODE_RE.search(content)
    exit_code = int(match.group(1)) if match else None
    if exit_code not in (None, 0) and status_map and not any(
        status in (FAILED, ERROR) for status in status_map.values()
    ):
        return {}, False
    return status_map, True


def _resolve_case(case: str, status_map: dict[str, str]) -> str | None:
    if case in status_map:
        return case
    if case.count("[") > case.count("]"):
        matches = [k for k in status_map if k.startswith(case)]
        if matches and len({status_map[k] in (PASSED, XFAIL) for k in matches}) == 1:
            return matches[0]
    return None


def case_status(case: str, status_map: dict[str, str]) -> str:
    key = _resolve_case(case, status_map)
    return "MISSING" if key is None else status_map[key]


def test_passed(case: str, status_map: dict[str, str]) -> bool:
    """FAIL_TO_PASS semantics: PASSED or XFAIL."""
    return case_status(case, status_map) in (PASSED, XFAIL)


def test_maintained(case: str, status_map: dict[str, str]) -> bool:
    """PASS_TO_PASS semantics: a skipped test is not a regression."""
    return case_status(case, status_map) in (PASSED, XFAIL, SKIPPED)
