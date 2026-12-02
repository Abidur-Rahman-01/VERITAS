"""The openhands harness profile (v4): training-format prompts, observations and accounting."""

from __future__ import annotations

from veritas import openhands as oh
from veritas.agent import Agent, initial_state
from veritas.backend import FakeBackend
from veritas.config import AgentConfig, CostConfig, StudyConfig
from veritas.sandbox import LocalSandbox
from veritas.tools import parse_tool_calls


def _sandbox(cfg, rows):
    return LocalSandbox(cfg, rows[0]["docker_image"])


def _script(turns):
    def policy(messages, seed):
        n = sum(1 for m in messages if m["role"] == "assistant")
        return turns[min(n, len(turns) - 1)]
    return policy


def test_system_prompt_is_the_training_prompt():
    text = oh.system_prompt()
    assert text.startswith("You are OpenHands agent")
    for name in ("execute_bash", "think", "finish", "str_replace_editor"):
        assert f": {name} ----" in text
    assert oh.is_openhands([{"role": "system", "content": text}])
    assert not oh.is_openhands([{"role": "system", "content": "You are a software engineer"}])


def test_openhands_episode(local_sandbox_cfg, repo_rows):
    sb = _sandbox(local_sandbox_cfg, repo_rows)
    try:
        state = initial_state("add() subtracts", sb.workdir, sb, profile="openhands",
                              repo="acme/calc")
        ws = state.workspace
        assert state.messages[1]["content"].startswith("<uploaded_files>\n/workspace/")
        assert "add() subtracts" in state.messages[1]["content"]
        turns = [
            "Let me look.\n\n<function=str_replace_editor>\n<parameter=command>view</parameter>\n"
            f"<parameter=path>{ws}/calc.py</parameter>\n</function>",
            "<function=execute_bash>\n<parameter=command>mkdir -p sub && cd sub</parameter>\n"
            "</function>",
            "<function=execute_bash>\n<parameter=command>pwd</parameter>\n</function>",
            "<function=think>\n<parameter=thought>add uses minus</parameter>\n</function>",
            "<function=str_replace_editor>\n<parameter=command>str_replace</parameter>\n"
            f"<parameter=path>{ws}/calc.py</parameter>\n<parameter=old_str>"
            "def add(a, b):\n    return a - b</parameter>\n<parameter=new_str>def add(a, b):\n"
            "    return a + b</parameter>\n</function>\ntrailing text after the call",
            "Done.\n<function=finish>\n<parameter=message>fixed</parameter>\n</function>",
        ]
        backend = FakeBackend(_script(turns))
        agent = Agent(backend, sb, AgentConfig(max_steps=20, profile="openhands"),
                      CostConfig(prompt_accounting="incremental"), None, 1)
        result = agent.run(state)
    finally:
        sb.close()
    msgs = result.state.messages
    assert result.termination == "finished"
    assert {m["role"] for m in msgs} == {"system", "user", "assistant"}
    assert not any("tool_calls" in m for m in msgs)
    observations = [m["content"] for m in msgs[2:] if m["role"] == "user"]
    assert all(o.startswith("EXECUTION RESULT of [") for o in observations)
    assert "Here's the result of running `cat -n` on" in observations[0]
    assert observations[2].split("\n")[1].endswith("/sub")  # cwd persisted from the cd
    assert "[Current working directory:" in observations[2]
    assert observations[3].endswith(oh.THINK_REPLY)
    assert "has been edited" in observations[4]
    # Text after the first call is dropped, as OpenHands stops at </function>.
    assert not any("trailing text" in m["content"] for m in msgs if m["role"] == "assistant")
    assert "+    return a + b" in result.final_diff
    assert result.state.billed_prompt_tokens < result.state.prompt_tokens


def test_no_call_reply_and_format_limit(local_sandbox_cfg, repo_rows):
    sb = _sandbox(local_sandbox_cfg, repo_rows)
    try:
        state = initial_state("x", sb.workdir, sb, profile="openhands", repo="acme/calc")
        agent = Agent(FakeBackend(lambda m, s: "I think I am done."), sb,
                      AgentConfig(max_steps=10, profile="openhands"), CostConfig(), None, 1)
        result = agent.run(state)
    finally:
        sb.close()
    assert result.termination == "format_errors"
    assert result.state.messages[3]["content"] == oh.NO_CALL_REPLY


def test_reference_turn_in_training_format():
    ref = {"role": "assistant", "content": "", "tool_calls": [{
        "id": "ref_0", "type": "function", "function": {"name": "str_replace_editor",
        "arguments": '{"command": "str_replace", "path": "calc.py", "old_str": "a - b", '
                     '"new_str": "a + b"}'}}]}
    messages = [{"role": "system", "content": oh.system_prompt()},
                {"role": "user", "content": oh.user_instruction("p", "acme/calc", "abc")}]
    adapted, tools = oh.adapt_request(messages, ref, [{"type": "function"}])
    assert tools is None and "tool_calls" not in adapted
    text = adapted["content"]
    assert text.startswith("<function=str_replace_editor>\n<parameter=command>str_replace")
    assert "<parameter=path>/workspace/acme__calc/calc.py</parameter>" in text
    call = parse_tool_calls(text).calls[0]
    assert call.arguments["new_str"] == "a + b" and call.arguments["path"].endswith("calc.py")
    legacy = [{"role": "system", "content": "s"}]
    assert oh.adapt_request(legacy, ref, ["t"]) == (ref, ["t"])


def test_v4_fields_change_the_digest_only_when_set(tmp_path):
    base = StudyConfig.model_validate({"study_id": "s", "root": str(tmp_path)})
    v4 = StudyConfig.model_validate({"study_id": "s", "root": str(tmp_path),
                                     "agent": {"profile": "openhands"}})
    assert base.digest() != v4.digest()


def test_editor_outside_the_repository(local_sandbox_cfg, repo_rows, tmp_path):
    from veritas.tools import ToolCall

    sb = _sandbox(local_sandbox_cfg, repo_rows)
    try:
        outside = str(tmp_path / "scratch" / "repro.py")
        made, _ = oh.execute(sb, ToolCall("str_replace_editor", {
            "command": "create", "path": outside, "file_text": "print(1)\n"}), 5000, sb.workdir,
            sb.workdir)
        seen, _ = oh.execute(sb, ToolCall("str_replace_editor", {
            "command": "view", "path": outside}), 5000, sb.workdir, sb.workdir)
        diff = sb.diff()
    finally:
        sb.close()
    assert "File created successfully" in made
    assert "print(1)" in seen
    assert "repro.py" not in diff


def test_observation_masking_keeps_task_packets_and_recent_observations():
    msgs = [{"role": "system", "content": oh.system_prompt()},
            {"role": "user", "content": "<uploaded_files>\n/workspace/a\n</uploaded_files>\nissue"}]
    for k in range(6):
        msgs.append({"role": "assistant", "content": f"<function=think>{k}</function>"})
        msgs.append({"role": "user", "content": oh.observation("execute_bash", f"out{k}")})
    msgs.append({"role": "user", "content": "<harness_evidence>packet</harness_evidence>"})
    assert oh.mask_observations(msgs, keep_last=2) == 4
    obs = [m["content"] for m in msgs if m["content"].startswith("EXECUTION RESULT")]
    assert obs[:4] == ["EXECUTION RESULT of [execute_bash]:\n" + oh.MASKED] * 4
    assert obs[4].endswith("out4") and obs[5].endswith("out5")
    assert msgs[1]["content"].endswith("issue") and msgs[-1]["content"].endswith("</harness_evidence>")
    assert oh.mask_observations(msgs, keep_last=2) == 0  # idempotent


def test_openhands_truncation_strings():
    text = "x" * 100
    cut = oh.truncate(text, 60)
    assert oh.TRUNCATED in cut and len(cut) <= 60 + 1
    assert oh._clip_file("y" * 20000).endswith(oh.CLIPPED)


def test_materialize_binary_file_is_not_applicable(tmp_path):
    """A patch that creates a non-UTF-8 file (e.g. committed build output) is not applicable."""
    import subprocess

    import pytest
    from veritas.refset import PatchError, materialize
    git = lambda *a: subprocess.run(["git", *a], cwd=tmp_path, check=True,
                                    capture_output=True, text=True).stdout
    git("init", "-q")
    (tmp_path / "b.bin").write_bytes(bytes([0x80, 0x81, 0x00]) + b"binary")
    git("add", "-N", "b.bin")
    patch = git("diff", "--binary")
    assert "GIT binary patch" in patch
    with pytest.raises(PatchError):
        materialize({"b.bin": None}, patch, ["b.bin"])
