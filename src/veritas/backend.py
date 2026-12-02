"""Model backends.

* ``HTTPBackend`` talks to ``veritas serve`` (``hfserver.py``): the single process that owns the GPU
  and provides generation, teacher-forced scoring and hidden states from one set of weights. This
  is the default for every phase, so rollouts, labels and probe features come from identical
  weights and numerics.
* ``OpenAIBackend`` talks to an OpenAI-compatible server (e.g. vLLM) and supports generation and
  token counting only. Use it, if at all, for the screening phase and record that you did.
* ``FakeBackend`` is deterministic and scripted, for tests and smoke runs.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from typing import Callable, Protocol

import httpx

import math
import threading
from pathlib import Path

from .config import BackendConfig, ServerConfig
from .openhands import adapt_request, is_openhands
from .tools import ParseResult, coerce_structured, parse_tool_calls
from .util import sha256_text


@dataclass
class Generation:
    text: str
    parsed: ParseResult
    prompt_tokens: int
    completion_tokens: int
    mean_logprob: float | None = None
    min_logprob: float | None = None
    mean_entropy: float | None = None
    finish_reason: str = "stop"


@dataclass
class ScoreRequest:
    """log p(reference assistant turn | messages), teacher-forced."""

    messages: list[dict]
    reference: dict
    tools: list[dict] | None = None
    # Optional token subsets of the reference to score separately: {name: [[container, [part,
    # ...]], ...]}. The server locates each container in the rendered reference turn (verbatim
    # or JSON-escaped) and each part inside it, and sums log-probs of the tokens they cover.
    focus: dict | None = None


@dataclass
class ScoreResult:
    logprob: float
    n_tokens: int
    error: str | None = None
    focus: dict | None = None  # {name: [logprob, n_tokens]}


@dataclass
class FeatureResult:
    hidden: list[list[float]] = field(default_factory=list)  # one vector per requested layer
    n_prompt_tokens: int = 0
    error: str | None = None


class Backend(Protocol):
    name: str

    def generate(
        self, messages: list[dict], tools: list[dict] | None, *, seed: int,
        temperature: float | None = None, max_new_tokens: int | None = None, prefix: str = "",
        stop: list[str] | None = None,
    ) -> Generation: ...

    def score(self, requests: list[ScoreRequest]) -> list[ScoreResult]: ...

    def features(self, prompts: list[list[dict]], tools: list[dict] | None) -> list[FeatureResult]: ...

    def count_tokens(self, text: str) -> int: ...

    def info(self) -> dict: ...


class BackendUnavailable(RuntimeError):
    pass


class ContextExceeded(RuntimeError):
    pass


class LocalRenderer:
    """The HF server's tokenizer and chat template, loaded in the client (no weights), so a
    generation server can be given the exact token ids the HF server would build."""

    def __init__(self, server: ServerConfig):
        from transformers import AutoTokenizer

        self.server = server
        self.tokenizer = AutoTokenizer.from_pretrained(server.model_path)
        if server.chat_template_path:
            self.tokenizer.chat_template = Path(server.chat_template_path).read_text(
                encoding="utf-8")

    def render(self, messages, tools, add_generation_prompt: bool) -> str:
        from .hfserver import _normalise

        return self.tokenizer.apply_chat_template(
            _normalise(messages), tools=tools or None, tokenize=False,
            add_generation_prompt=add_generation_prompt, **self.server.chat_template_kwargs)

    def encode(self, text: str) -> list[int]:
        return self.tokenizer(text, add_special_tokens=False)["input_ids"]


class HTTPBackend:
    def __init__(self, cfg: BackendConfig, server: ServerConfig | None = None):
        self.cfg = cfg
        self.name = cfg.model
        self.client = httpx.Client(base_url=cfg.base_url, timeout=cfg.request_timeout_seconds)
        self._info: dict | None = None
        self._server = server
        self._renderer: LocalRenderer | None = None
        self.gen_client = (httpx.Client(base_url=cfg.generate_url.rstrip("/"),
                                        timeout=cfg.request_timeout_seconds)
                           if cfg.generate_url else None)
        self.score_client = (httpx.Client(base_url=cfg.score_url.rstrip("/"),
                                          timeout=cfg.request_timeout_seconds)
                             if cfg.score_url else None)

    _renderer_lock = threading.Lock()

    @property
    def renderer(self) -> LocalRenderer:
        # Built once, under a lock: transformers' lazy imports are not thread-safe and collect
        # workers call this concurrently.
        if self._renderer is None:
            with self._renderer_lock:
                if self._renderer is None:
                    if self._server is None:
                        raise BackendUnavailable(
                            "generate_url needs the server config to render prompts")
                    self._renderer = LocalRenderer(self._server)
        return self._renderer

    def _post(self, path: str, payload: dict) -> dict:
        response = self.client.post(path, json=payload)
        if response.status_code == 413:
            raise ContextExceeded(response.json().get("error", "context exceeded"))
        if response.status_code != 200:
            raise BackendUnavailable(f"{path}: HTTP {response.status_code}: {response.text[:500]}")
        return response.json()

    def info(self) -> dict:
        if self._info is None:
            try:
                response = self.client.get("/info")
                response.raise_for_status()
                self._info = response.json()
            except httpx.HTTPError:
                if self.gen_client is None:
                    raise
                # Generation-only phases run while the HF server is down (one GPU).
                return {"model": self._server.model_path if self._server else self.cfg.model,
                        "backend": "vllm", "generate_url": self.cfg.generate_url}
        return self._info

    def _generate_vllm(self, messages, tools, seed, temperature, max_new_tokens, prefix,
                       stop) -> Generation:
        r = self.renderer
        ids = r.encode(r.render(messages, tools, True) + prefix)
        limit = self._server.max_context_tokens if self._server else None
        if limit and len(ids) + max_new_tokens > limit:
            raise ContextExceeded(f"prompt of {len(ids)} tokens leaves no room to generate")
        payload = {
            "model": self.cfg.model, "prompt": ids, "seed": int(seed) % (2 ** 31),
            "temperature": temperature, "top_p": self.cfg.top_p if temperature > 0 else 1.0,
            "max_tokens": max_new_tokens, "logprobs": 20, "skip_special_tokens": False,
        }
        if self.cfg.top_k and temperature > 0:
            payload["top_k"] = self.cfg.top_k
        if stop:
            payload["stop"] = stop
            payload["include_stop_str_in_output"] = True
        response = self.gen_client.post("/v1/completions", json=payload)
        if response.status_code == 400 and "context" in response.text.lower():
            raise ContextExceeded(response.text[:300])
        if response.status_code != 200:
            raise BackendUnavailable(f"vLLM: HTTP {response.status_code}: {response.text[:500]}")
        data = response.json()
        choice = data["choices"][0]
        text = choice.get("text") or ""
        for marker in ("<|im_end|>", "<|endoftext|>"):
            text = text.replace(marker, "")
        lp = choice.get("logprobs") or {}
        token_lps = [v for v in (lp.get("token_logprobs") or []) if v is not None]
        # Entropy over the top-20 alternatives: a lower bound on the full-vocabulary entropy the
        # HF server reports (recorded as a v4 deviation; used only as a runtime feature).
        entropies = [-sum(math.exp(v) * v for v in top.values())
                     for top in (lp.get("top_logprobs") or []) if top]
        usage = data.get("usage") or {}
        text = prefix + text
        return Generation(
            text=text, parsed=parse_tool_calls(text),
            prompt_tokens=int(usage.get("prompt_tokens", len(ids))),
            completion_tokens=int(usage.get("completion_tokens", len(token_lps))),
            mean_logprob=sum(token_lps) / len(token_lps) if token_lps else None,
            min_logprob=min(token_lps) if token_lps else None,
            mean_entropy=sum(entropies) / len(entropies) if entropies else None,
            finish_reason="length" if choice.get("finish_reason") == "length" else "stop",
        )

    def generate(self, messages, tools, *, seed, temperature=None, max_new_tokens=None,
                 prefix="", stop=None):
        temperature = self.cfg.temperature if temperature is None else temperature
        max_new_tokens = max_new_tokens or self.cfg.max_new_tokens
        if self.gen_client is not None:
            return self._generate_vllm(messages, tools, seed, temperature, max_new_tokens,
                                       prefix, stop or [])
        data = self._post("/generate", {
            "prefix": prefix,
            "messages": messages, "tools": tools, "seed": seed,
            "temperature": temperature, "top_p": self.cfg.top_p,
            "max_new_tokens": max_new_tokens,
            **({"top_k": self.cfg.top_k} if self.cfg.top_k else {}),
            **({"stop": stop} if stop else {}),
        })
        parsed = parse_tool_calls(data["text"])
        return Generation(
            text=data["text"], parsed=parsed, prompt_tokens=data["prompt_tokens"],
            completion_tokens=data["completion_tokens"], mean_logprob=data.get("mean_logprob"),
            min_logprob=data.get("min_logprob"), mean_entropy=data.get("mean_entropy"),
            finish_reason=data.get("finish_reason", "stop"),
        )

    def _score_one_vllm(self, messages, reference, tools, focus) -> ScoreResult:
        """log p(reference | messages) from vLLM prompt_logprobs. Prompt and reference are
        rendered and tokenised exactly as the HF server does (``hfserver.HFModel.score``)."""
        from .hfserver import focus_sums

        r = self.renderer
        prompt = r.render(messages, tools, True)
        full = r.render(messages + [reference], tools, False)
        if not full.startswith(prompt):
            return ScoreResult(float("nan"), 0, "chat template is not prefix-stable for this "
                                                "reference")
        target_text = full[len(prompt):]
        prompt_ids, target_ids = r.encode(prompt), r.encode(target_text)
        limit = self._server.max_context_tokens if self._server else None
        if not target_ids or (limit and len(prompt_ids) + len(target_ids) + 1 > limit):
            return ScoreResult(float("nan"), 0, "context exceeded")
        ids = prompt_ids + target_ids
        response = self.score_client.post("/v1/completions", json={
            "model": self.cfg.model, "prompt": ids, "max_tokens": 1, "temperature": 0.0,
            "prompt_logprobs": 0})
        if response.status_code != 200:
            return ScoreResult(float("nan"), 0, f"vLLM HTTP {response.status_code}: "
                                                f"{response.text[:300]}")
        plp = response.json()["choices"][0]["prompt_logprobs"]
        token_lp = []
        for pos in range(len(prompt_ids), len(ids)):
            entry = (plp[pos] or {}).get(str(ids[pos]))
            if entry is None:
                return ScoreResult(float("nan"), 0, f"no prompt logprob at position {pos}")
            token_lp.append(float(entry["logprob"]))
        result = ScoreResult(sum(token_lp), len(target_ids), None)
        if focus:
            enc = r.tokenizer(target_text, add_special_tokens=False, return_offsets_mapping=True)
            result.focus = (focus_sums(target_text, enc["offset_mapping"], token_lp, focus)
                            if list(enc["input_ids"]) == list(target_ids)
                            else {name: None for name in focus})
        return result

    def score(self, requests):
        if self.score_client is not None:
            from concurrent.futures import ThreadPoolExecutor

            jobs = []
            for r in requests:
                reference, tools = adapt_request(r.messages, r.reference, r.tools)
                jobs.append((r.messages, reference, tools, r.focus))
            with ThreadPoolExecutor(max_workers=4) as pool:
                return list(pool.map(lambda j: self._score_one_vllm(*j), jobs))
        rows = []
        for r in requests:
            reference, tools = adapt_request(r.messages, r.reference, r.tools)
            rows.append({"messages": r.messages, "reference": reference, "tools": tools,
                         **({"focus": r.focus} if r.focus else {})})
        data = self._post("/score", {"requests": rows})
        return [ScoreResult(**row) for row in data["results"]]

    def features(self, prompts, tools):
        if prompts and is_openhands(prompts[0]):
            tools = None
        data = self._post("/features", {"prompts": prompts, "tools": tools})
        return [FeatureResult(**row) for row in data["results"]]

    def count_tokens(self, text):
        if self.gen_client is not None:
            return len(self.renderer.encode(text))
        return int(self._post("/tokenize", {"text": text})["count"])


class OpenAIBackend:
    def __init__(self, cfg: BackendConfig):
        self.cfg = cfg
        self.name = cfg.model
        headers = {}
        if cfg.api_key_env:
            headers["Authorization"] = f"Bearer {os.environ[cfg.api_key_env]}"
        self.client = httpx.Client(
            base_url=cfg.base_url.rstrip("/"), timeout=cfg.request_timeout_seconds, headers=headers
        )

    def info(self) -> dict:
        return {"model": self.cfg.model, "backend": "openai", "base_url": self.cfg.base_url}

    def generate(self, messages, tools, *, seed, temperature=None, max_new_tokens=None,
                 prefix="", stop=None):
        if prefix:
            raise NotImplementedError("the OpenAI backend cannot prefill the reply")
        payload = {
            "model": self.cfg.model, "messages": messages, "seed": seed,
            "temperature": self.cfg.temperature if temperature is None else temperature,
            "top_p": self.cfg.top_p, "max_tokens": max_new_tokens or self.cfg.max_new_tokens,
            "logprobs": True,
        }
        if tools:
            payload["tools"] = tools
        if self.cfg.chat_template_kwargs:
            payload["chat_template_kwargs"] = self.cfg.chat_template_kwargs
        response = self.client.post("/v1/chat/completions", json=payload)
        if response.status_code != 200:
            raise BackendUnavailable(f"HTTP {response.status_code}: {response.text[:500]}")
        data = response.json()
        choice = data["choices"][0]
        message = choice["message"]
        text = message.get("content") or ""
        parsed = coerce_structured(message.get("tool_calls") or [])
        if not parsed.calls:
            parsed = parse_tool_calls(text)
        lps = [t["logprob"] for t in ((choice.get("logprobs") or {}).get("content") or [])]
        usage = data.get("usage", {})
        return Generation(
            text=text, parsed=parsed, prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
            mean_logprob=(sum(lps) / len(lps)) if lps else None,
            min_logprob=min(lps) if lps else None, finish_reason=choice.get("finish_reason") or "",
        )

    def score(self, requests):
        raise BackendUnavailable("teacher-forced scoring requires `veritas serve` (HTTPBackend)")

    def features(self, prompts, tools):
        raise BackendUnavailable("hidden-state features require `veritas serve` (HTTPBackend)")

    def count_tokens(self, text):
        response = self.client.post("/tokenize", json={"model": self.cfg.model, "prompt": text})
        response.raise_for_status()
        return int(response.json()["count"])


class FakeBackend:
    """Deterministic backend for tests. ``policy(messages, seed)`` returns the reply text."""

    def __init__(
        self,
        policy: Callable[[list[dict], int], str],
        scorer: Callable[[ScoreRequest], float] | None = None,
        hidden_dim: int = 8,
        n_layers: int = 3,
    ):
        self.name = "fake"
        self.policy = policy
        self.scorer = scorer
        self.hidden_dim = hidden_dim
        self.n_layers = n_layers
        self.calls = 0
        self.last_prefix: str | None = None

    def info(self) -> dict:
        return {"model": "fake", "backend": "fake", "n_feature_layers": self.n_layers}

    def generate(self, messages, tools, *, seed, temperature=None, max_new_tokens=None,
                 prefix="", stop=None):
        self.calls += 1
        self.last_prefix = prefix
        text = prefix + self.policy(messages, seed)
        prompt = sum(self.count_tokens(str(m.get("content") or "")) for m in messages)
        return Generation(
            text=text, parsed=parse_tool_calls(text), prompt_tokens=prompt,
            completion_tokens=self.count_tokens(text), mean_logprob=-0.5, min_logprob=-3.0,
            mean_entropy=1.0,
        )

    def score(self, requests):
        out = []
        for request in requests:
            if self.scorer is None:
                value = -int(sha256_text(repr(request.messages))[:6], 16) / float(1 << 24)
            else:
                value = self.scorer(request)
            out.append(ScoreResult(logprob=value, n_tokens=10))
        return out

    def features(self, prompts, tools):
        results = []
        for prompt in prompts:
            digest = sha256_text(repr(prompt))
            vector = [int(digest[i * 2:i * 2 + 2], 16) / 255.0 for i in range(self.hidden_dim)]
            results.append(FeatureResult(hidden=[vector] * self.n_layers, n_prompt_tokens=1))
        return results

    def count_tokens(self, text):
        return len(text.split())


def make_backend(cfg: BackendConfig, server: ServerConfig | None = None) -> Backend:
    if cfg.kind == "hf_server":
        return HTTPBackend(cfg, server)
    if cfg.kind == "openai":
        return OpenAIBackend(cfg)
    raise ValueError("the fake backend is constructed directly in tests")
