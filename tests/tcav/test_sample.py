from veritas.backend import ContextExceeded, FakeBackend
from veritas.tcav.sample import sample_next_action, sample_seed
from veritas.util import stable_unit_interval

MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "[HARNESS] packet"}]
VIEW = ("<function=str_replace_editor>\n<parameter=command>view</parameter>\n"
        "<parameter=path>/workspace/repo/calc.py</parameter>\n</function>")
THINK = "<function=think>\n<parameter=thought>hmm</parameter>\n</function>"


def run(policy, **kw):
    args = {"seed": 5, "openhands": True, "max_turns": 3, "max_new_tokens": 1536} | kw
    return sample_next_action(FakeBackend(policy), MSGS, **args)


def test_identical_packets_give_identical_samples():
    def policy(messages, seed):
        return VIEW if stable_unit_interval(str(seed), messages[-1]["content"]) < 0.5 else THINK

    seeds = [sample_seed(7000, j, 3) for j in range(16)]
    first = [run(policy, seed=s) for s in seeds]
    again = [run(policy, seed=s) for s in seeds]
    assert first == again
    assert len({sample_seed(7000, j, 3) for j in range(16)}) == 16


def test_think_then_call_continues_to_the_acting_call():
    def policy(messages, seed):
        return THINK if messages[-1]["content"].startswith("[HARNESS") else VIEW

    out = run(policy)
    assert out["status"] == "action" and out["turns"] == 2
    assert out["call"]["name"] == "str_replace_editor"


def test_no_call_in_every_turn_is_no_action():
    out = run(lambda m, s: "I am not sure what to do.")
    assert out["status"] == "no_action" and out["turns"] == 3 and out["call"] is None


def test_context_exceeded_is_recorded():
    def policy(messages, seed):
        raise ContextExceeded("too long")

    out = run(policy)
    assert out["status"] == "context_exceeded"


def test_legacy_profile_uses_tool_call_format():
    out = run(lambda m, s: '<tool_call>{"name": "finish", "arguments": {"message": "x"}}'
                           "</tool_call>", openhands=False)
    assert out["status"] == "action" and out["call"]["name"] == "finish"
