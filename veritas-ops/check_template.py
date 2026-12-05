"""Which chat rendering did SWE-Lego see in training? Score its own training turns under each.

Renderings of a trajectory prefix (system, user, assistant, user, ...):
  plain      <|im_start|>assistant\n{content}<|im_end|> for every assistant turn
  think_last as plain, but the scored (last) assistant turn starts with an empty think block
  think_all  every assistant turn starts with an empty think block
The scored quantity is the mean log-prob of the last assistant turn's content tokens (think
tokens excluded), via vLLM prompt_logprobs. The rendering with the highest likelihood is the
training format. Usage: python check_template.py PARQUET N_TRAJ [URL]
"""
import json
import random
import statistics as st
import sys

import httpx
import pyarrow.parquet as pq
from transformers import AutoTokenizer

TOK = AutoTokenizer.from_pretrained("/home/user/models/SWE-Lego-Qwen3-8B")
THINK = "<think>\n\n</think>\n\n"


def enc(text):
    return TOK(text, add_special_tokens=False)["input_ids"]


def build(messages, mode):
    ids, span = [], None
    last = max(i for i, m in enumerate(messages) if m["role"] == "assistant")
    for i, m in enumerate(messages):
        head = f"<|im_start|>{m['role']}\n"
        think = m["role"] == "assistant" and (mode == "think_all" or (mode == "think_last" and i == last))
        ids += enc(head + (THINK if think else ""))
        body = enc(m["content"])
        if i == last:
            span = (len(ids), len(ids) + len(body))
        ids += body + enc("<|im_end|>\n")
    return ids, span


def score(client, ids, span):
    r = client.post("/v1/completions", json={"model": "actor1", "prompt": ids, "max_tokens": 1,
                                             "prompt_logprobs": 0, "temperature": 0})
    r.raise_for_status()
    plp = r.json()["choices"][0]["prompt_logprobs"]
    vals = []
    for pos in range(*span):
        entry = plp[pos]
        tok = str(ids[pos])
        vals.append(entry[tok]["logprob"] if tok in entry else next(iter(entry.values()))["logprob"])
    return sum(vals) / len(vals)


def main():
    path, n = sys.argv[1], int(sys.argv[2])
    url = sys.argv[3] if len(sys.argv) > 3 else "http://127.0.0.1:8000"
    rows = pq.read_table(path, columns=["messages"]).to_pylist()
    random.Random(0).shuffle(rows)
    client = httpx.Client(base_url=url, timeout=600)
    res = {"plain": [], "think_last": [], "think_all": []}
    used = 0
    for row in rows:
        msgs = json.loads(row["messages"]) if isinstance(row["messages"], str) else row["messages"]
        msgs = [{"role": m["role"], "content": m["content"]} for m in msgs]
        # Cut after the k-th assistant turn (k random in 3..12) to keep prompts short.
        k = random.Random(used).randint(3, 12)
        cut, seen = None, 0
        for i, m in enumerate(msgs):
            if m["role"] == "assistant":
                seen += 1
                if seen == k:
                    cut = i
                    break
        if cut is None:
            continue
        prefix = msgs[:cut + 1]
        if len(enc("".join(m["content"] for m in prefix))) > 30000:
            continue
        for mode in res:
            ids, span = build(prefix, mode)
            res[mode].append(score(client, ids, span))
        used += 1
        if used >= n:
            break
    diffs_last = [a - b for a, b in zip(res["plain"], res["think_last"])]
    diffs_all = [a - b for a, b in zip(res["plain"], res["think_all"])]
    out = {mode: {"mean_token_logprob": st.mean(v), "n": len(v)} for mode, v in res.items()}
    out["plain_minus_think_last"] = {"mean": st.mean(diffs_last),
                                     "share_plain_higher": sum(d > 0 for d in diffs_last) / len(diffs_last)}
    out["plain_minus_think_all"] = {"mean": st.mean(diffs_all),
                                    "share_plain_higher": sum(d > 0 for d in diffs_all) / len(diffs_all)}
    print(json.dumps(out, indent=1))


if __name__ == "__main__":
    main()
