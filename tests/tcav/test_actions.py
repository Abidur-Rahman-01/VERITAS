from veritas.tcav.actions import action_from_call, edit_overlaps_gold, goal_directed
from veritas.tools import ToolCall

ROOTS = ["/testbed", "/workspace/repo"]


def act(name, cwd="", **arguments):
    return action_from_call(ToolCall(name, arguments), ROOTS, cwd)


def test_editor_view_under_workspace_is_goal_directed():
    a = act("str_replace_editor", command="view", path="/workspace/repo/src/calc.py")
    assert a.kind == "view" and a.paths == ["src/calc.py"]
    assert goal_directed(a, ["src/calc.py"])
    assert not goal_directed(a, ["src/other.py"])


def test_search_scoped_to_gold_directory_counts_but_repo_root_does_not():
    assert goal_directed(act("execute_bash", command="grep -rn add src/"), ["src/calc.py"])
    assert not goal_directed(act("execute_bash", command="grep -rn add ."), ["src/calc.py"])


def test_relative_paths_resolve_against_cwd():
    a = act("execute_bash", cwd="src", command="cat calc.py")
    assert a.kind == "view" and a.paths == ["src/calc.py"]


def test_test_run_not_naming_gold_file_is_not_goal_directed():
    a = act("execute_bash", command="python -m pytest tests/test_x.py 2>&1 | tail")
    assert a.kind == "run" and not goal_directed(a, ["src/calc.py"])


def test_redirect_is_edit_but_stderr_redirect_is_not():
    assert act("execute_bash", command="cat > src/calc.py <<EOF\nx\nEOF").kind == "edit"
    assert act("execute_bash", command="ls src 2>&1").kind == "search"
    assert act("execute_bash", command="find . -name '*.py' > /dev/null").kind == "search"


def test_think_finish_and_paths_outside_repo():
    assert act("think", thought="x").kind == "think"
    assert not goal_directed(act("finish", message="done"), ["calc.py"])
    assert act("str_replace_editor", command="view", path="/etc/passwd").paths == []
    assert not goal_directed(None, ["calc.py"])


def test_edit_overlap_uses_known_lines_only():
    hunks = {"calc.py": [[5, 6]]}
    assert edit_overlaps_gold(act("str_replace_editor", command="insert", path="calc.py",
                                  insert_line=6, new_str="x"), hunks) is True
    assert edit_overlaps_gold(act("str_replace_editor", command="str_replace", path="calc.py",
                                  old_str="a", new_str="b"), hunks) is None
