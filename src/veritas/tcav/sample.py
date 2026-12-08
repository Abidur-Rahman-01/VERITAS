"""Next-action sampling with common random numbers.

From a checkpoint transcript plus one condition's packet, the agent is sampled until its first
acting tool call. A ``think`` call gets the harness's think observation and a turn without a
call gets the harness's normal reply, and generation continues, as in the v4 agent loop. Sample
j uses the same seeds under every condition, so condition contrasts are paired.
"""

from __future__ import annotations

from .. import openhands as oh
from ..agent import FORMAT_REMINDER
from ..backend import Backend, ContextExceeded
from ..tools import TOOLS, parse_tool_calls
from ..util import sha256_text


def sample_seed(seed_base: int, j: int, step: int) -> int:
    """Seed of sample j's first turn; the same under every condition (the agent loop's scheme)."""
    return (seed_base + j) * 100003 + step


def sample_next_action(backend: Backend, messages: list[dict], *, seed: int, openhands: bool,
                       max_turns: int, max_new_tokens: int) -> dict:
    msgs = list(messages)
    used = turns = 0
    texts: list[str] = []
    for turn in range(max_turns):
        remaining = max_new_tokens - used
        if remaining <= 0:
            break
        try:
            if openhands:
                gen = backend.generate(msgs, None, seed=seed + turn, max_new_tokens=remaining,
                                       stop=[oh.STOP])
            else:
                gen = backend.generate(msgs, TOOLS, seed=seed + turn, max_new_tokens=remaining)
        except ContextExceeded:
            return {"status": "context_exceeded", "turns": turns, "call": None,
                    "completion_tokens": used, "text_sha256": sha256_text("".join(texts))}
        turns += 1
        used += gen.completion_tokens
        texts.append(gen.text)
        if openhands:
            content = oh.cut_after_first_call(gen.text).strip()
            calls = parse_tool_calls(content).calls[:1]
            msgs.append({"role": "assistant", "content": content})
            if not calls:
                msgs.append({"role": "user", "content": oh.NO_CALL_REPLY})
                continue
            if calls[0].name == "think":
                msgs.append({"role": "user", "content": oh.observation("think", oh.THINK_REPLY)})
                continue
        else:
            calls = gen.parsed.calls[:1]
            if not calls:
                msgs.append({"role": "assistant", "content": gen.text})
                msgs.append({"role": "user", "content": FORMAT_REMINDER})
                continue
        call = calls[0]
        return {"status": "action", "turns": turns,
                "call": {"name": call.name, "arguments": call.arguments},
                "completion_tokens": used, "text_sha256": sha256_text("".join(texts))}
    return {"status": "no_action", "turns": turns, "call": None, "completion_tokens": used,
            "text_sha256": sha256_text("".join(texts))}
