"""Measurement-validity variants of the AEV_LL label (reliability ceiling, placebos, edit tokens).

Every variant re-scores the frozen checkpoints of a *source* study with the scorer study's actor
and writes one JSON per checkpoint under ``<scorer run>/variants/<source study>/<variant>/``. The
source run directory is only read. Variants (all relative to their own neutral packet):

* ``standard``  — the original label conditions, re-run, plus edit-token AEV (``focus``). For the
  source actor itself this is a test-retest of the whole labelling path.
* ``order``     — every family subset with the packet order reversed (set-level reliability).
* ``format``    — item singles in an alternative, meaning-preserving packet/card template.
* ``paraphrase``— item singles with model-written fields (claim, expected) paraphrased by the
  scorer; tool output (``observed``) is kept verbatim. Paraphrases that drop an identifier,
  number or path are discarded (reported).
* ``placebo_crosstask`` — each item replaced by a same-family item from another task (another
  repository when possible): well-formed but irrelevant content of the same kind.
* ``placebo_length``    — each item's text replaced by neutral filler of the same token length,
  keeping its card header: presence and length without content.

Added 2026-12-05 for the generalizability study and known-groups control (fix plan §13.1-13.2,
preregistration addendum ``docs/PREREG_ADDENDUM_2026-12-05.md``):

* ``placebo_crosstask_format`` — the ``placebo_crosstask`` donor rendered in the ``format``
  variant's alternative template (placebo x format cell of the 2x2 design, N1).
* ``placebo_crosstask_2`` — a second, independent cross-task donor in the original format (placebo
  reliability, N1).
* ``ladder`` — the gold-location ladder L0-L3 (``veritas.ladder``) plus a re-score of the
  checkpoint's real F5 items, each against the neutral packet, with the max-reference value of
  Eq. (1) and the gold-reference value (N2).
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Callable

from .aev import Reference, all_subsets, build_references, score_rendered
from .evidence import FAMILY_NAMES, EvidenceItem, render_packet
from .util import atomic_write_json, read_json, sha256_text

VARIANTS = ("standard", "order", "format", "paraphrase", "placebo_crosstask", "placebo_length",
            "placebo_crosstask_format", "placebo_crosstask_2", "ladder")
PLACEBO_DRAW2_SALT = "placebo-draw-2"

ALT_HEADER = (
    "Notes gathered by the harness at checkpoint {checkpoint} about the repository as it is now. "
    "Entries labelled `model opinion` come from a model and can be mistaken. Use any that help "
    "and disregard the others."
)
ALT_NEUTRAL = "Checkpoint {checkpoint}: the harness has nothing to add. Keep working on the issue."
FILLER = (
    "This note is a placeholder kept for bookkeeping by the harness. It carries no information "
    "about the issue, the repository or the tests, and it can be ignored. "
)
PARAPHRASE_PROMPT = (
    "Rewrite the text below using different wording and sentence structure. Keep its meaning and "
    "keep every identifier, file name, path, number, test name and code fragment exactly as "
    "written. Do not add or remove information. Reply with the rewritten text only.\n\n"
    "Text:\n{text}"
)
_PROTECTED = re.compile(r"`[^`]+`|[\w./-]+\.(?:py|txt|cfg|toml|rst|json|yaml|yml)\b|"
                        r"\b\w+(?:\.\w+)+\b|\b\w*_\w+\b|\b\w+\(\)|\b\d+(?:\.\d+)?\b")


def protected_tokens(text: str) -> set[str]:
    """Identifiers, paths, numbers and code spans that a faithful paraphrase must keep."""
    return {m.group(0).strip("`") for m in _PROTECTED.finditer(text or "")}


def paraphrase_ok(original: str, rewritten: str) -> bool:
    if not rewritten or not rewritten.strip():
        return False
    if rewritten.strip() == original.strip():
        return False
    return all(tok in rewritten for tok in protected_tokens(original))


def render_item_alt(index: int, item: EvidenceItem) -> str:
    basis = "observed by the harness" if item.basis == "observed" else "model opinion"
    lines = [f"[{index}] {FAMILY_NAMES[item.family].capitalize()} ({basis})",
             f"- Statement: {item.claim}"]
    if item.location:
        lines.append(f"- Where: {item.location}")
    if item.observed:
        lines.append(f"- Output:\n{item.observed}")
    if item.expected_if_observed:
        lines.append(f"- What was expected: {item.expected_if_observed}")
    return "\n".join(lines)


def render_packet_alt(items: list[EvidenceItem], checkpoint: int, token_cap: int,
                      count_tokens: Callable[[str], int]) -> tuple[str, list[str], int]:
    """Same inclusion rule and cap as ``evidence.render_packet``, alternative wording/format."""
    header = ALT_HEADER.format(checkpoint=checkpoint)
    used = count_tokens(header)
    cards, included = [], []
    for item in items:
        card = render_item_alt(len(cards) + 1, item)
        tokens = count_tokens("\n\n" + card)
        if used + tokens > token_cap:
            continue
        cards.append(card)
        included.append(item.evidence_id)
        used += tokens
    while cards:
        text = header + "\n\n" + "\n\n".join(cards)
        total = count_tokens(text)
        if total <= token_cap:
            return text, included, total
        cards.pop()
        included.pop()
    text = ALT_NEUTRAL.format(checkpoint=checkpoint)
    return text, [], count_tokens(text)


def filler_like(text: str, count_tokens: Callable[[str], int]) -> str:
    """Neutral filler with (at most) the token length of ``text``."""
    if not text:
        return ""
    target = count_tokens(text)
    words = (FILLER * (1 + 4 * target // max(1, count_tokens(FILLER)))).split(" ")
    lo, hi = 1, len(words)
    while lo < hi:  # longest word prefix whose token count does not exceed the target
        mid = (lo + hi + 1) // 2
        if count_tokens(" ".join(words[:mid])) <= target:
            lo = mid
        else:
            hi = mid - 1
    return " ".join(words[:lo])


def _rank(seed: str, key: str) -> str:
    return hashlib.sha256(f"{seed}|{key}".encode()).hexdigest()


def choose_donor(item: dict, task_id: str, repo_of: Callable[[str], str],
                 donors: list[tuple[str, dict]], salt: str = "",
                 exclude: tuple[str, ...] = ()) -> dict | None:
    """Deterministic same-family donor from another task, preferring another repository.

    ``salt`` and ``exclude`` give further independent draws (the default reproduces the original
    ``placebo_crosstask`` donor exactly)."""
    same = [(t, d) for t, d in donors if d["family"] == item["family"] and t != task_id
            and d["evidence_id"] not in exclude]
    if not same:
        return None
    other_repo = [(t, d) for t, d in same if repo_of(t) != repo_of(task_id)]
    pool = other_repo or same
    seed = f"{salt}|{item['evidence_id']}" if salt else item["evidence_id"]
    return min(pool, key=lambda td: _rank(seed, td[1]["evidence_id"]))[1]


class VariantScorer:
    """Runs one variant for one source study, using ``scorer`` (a ``Study``) for model access."""

    def __init__(self, scorer, source_dir: str | Path, variant: str,
                 cards_dir: str | Path | None = None):
        from .config import StudyConfig
        from .study import Study

        if variant not in VARIANTS:
            raise ValueError(f"unknown variant {variant!r}; choose from {VARIANTS}")
        self.scorer, self.variant = scorer, variant
        self.source = Path(source_dir)
        src_cfg = StudyConfig.model_validate(read_json(self.source / "config.json")["config"])
        self.src_cfg = src_cfg.model_copy(update={"root": str(self.source.parent)})
        self.src = Study(self.src_cfg, backend=scorer.backend)
        self.src.count_tokens = scorer.count_tokens
        self._donors: list[tuple[str, dict]] | None = None
        self._repo = {t: task.repo for t, task in self.src.tasks.items()}
        # ladder: reuse the cards another scorer built (so every actor scores identical cards)
        self.cards_dir = Path(cards_dir) if cards_dir else None

    # --- shared ------------------------------------------------------------------------------
    @property
    def cfg(self):
        return self.scorer.cfg

    def out_path(self, key: str) -> Path:
        return self.scorer.path("variants", self.src_cfg.study_id, self.variant, f"{key}.json")

    def references(self, export: dict) -> list[Reference]:
        task = self.src.tasks[export["task_id"]]
        patches = self.src.reference_patches(task)
        refs = build_references(self.src.base_files(task, patches), export["diff"], patches,
                                self.cfg.label.reference_format)
        if not refs:
            raise RuntimeError("no reference could be built for this checkpoint")
        return refs

    def donors(self) -> list[tuple[str, dict]]:
        if self._donors is None:
            self._donors = []
            for key in self.src.checkpoint_keys():
                export = read_json(self.source / "checkpoints" / f"{key}.json")
                self._donors += [(export["task_id"], i) for i in export["items"]]
        return self._donors

    def _render(self, export: dict, items: list[EvidenceItem], alt: bool = False):
        renderer = render_packet_alt if alt else render_packet
        text, included, _ = renderer(items, export["index"], self.cfg.evidence.packet_token_cap,
                                     self.scorer.count_tokens)
        return export["messages"] + [{"role": "user", "content": text}], included

    def donor(self, item: dict, task_id: str) -> dict | None:
        """The original ``placebo_crosstask`` donor of ``item``."""
        return choose_donor(item, task_id, lambda t: self._repo.get(t, t), self.donors())

    def repo_files(self, task_id: str) -> list[str]:
        """Files tracked at the base commit (cached per task in the scorer run)."""
        cache = self.scorer.path("repo_files", f"{task_id}.json")
        if cache.exists():
            return read_json(cache)
        task = self.src.tasks[task_id]
        listing = "git -c safe.directory='*' ls-files --cached --others --exclude-standard"
        if self.src.cfg.sandbox.kind == "docker":
            # A throwaway container of the task image (no workspace preparation): the files the
            # agent's workspace starts from, i.e. tracked plus untracked-but-not-ignored files.
            from .sandbox import _docker, _inspect

            workdir = self.src.cfg.sandbox.workdir or _inspect(task.image)[1]
            output = _docker(["run", "--rm", "--network", "none", "--entrypoint", "/bin/bash",
                              task.image, "-c", f"cd {workdir} && {listing}"], 600)
        else:
            sandbox = self.src.open(task)
            try:
                res = sandbox.exec(listing, timeout=300)
                if res.exit_code != 0:
                    raise RuntimeError(f"git ls-files failed: {res.output[-300:]}")
                output = res.output
            finally:
                sandbox.close()
        files = sorted({line.strip() for line in output.splitlines() if line.strip()})
        atomic_write_json(cache, files)
        return files

    def ladder_cards(self, export: dict) -> dict:
        from .ladder import ladder_cards

        if self.cards_dir is not None:
            built = read_json(self.cards_dir / f"{export['checkpoint_key']}.json")
            return {k: built[k] for k in ("cards", "gold", "wrong_file", "wrong_file_rule",
                                         "l0_donor")}
        task = self.src.tasks[export["task_id"]]
        patches = self.src.reference_patches(task)
        base = self.src.base_files(task, patches)
        f5 = next((i for i in export["items"] if i["family"] == "F5"),
                  {"family": "F5", "evidence_id": export["checkpoint_key"]})
        return ladder_cards(export, task.gold_patch, base, self.repo_files(task.instance_id),
                            lambda: self.donor(f5, export["task_id"]))

    def work_ladder(self, key: str, export: dict, refs: list[Reference]) -> dict:
        built = self.ladder_cards(export)
        msgs, included = self._render(export, [])
        rendered = [("family_subset", (), msgs, included)]
        texts = {}
        for level, card in sorted(built["cards"].items()):
            msgs, included = self._render(export, [EvidenceItem.model_validate(card)])
            rendered.append(("ladder", (level,), msgs, included))
            texts[level] = sha256_text(msgs[-1]["content"])
        for raw in export["items"]:
            if raw["family"] == "F5":
                msgs, included = self._render(export, [EvidenceItem.model_validate(raw)])
                rendered.append(("real_f5", (raw["evidence_id"],), msgs, included))
        scored = score_rendered(self.scorer.backend, rendered, refs,
                                self.cfg.label.normalize_per_token)
        neutral = scored[0]

        def gold_value(row):
            a, b = row["logprobs"].get("gold"), neutral["logprobs"].get("gold")
            n = row["ntokens"].get("gold") or 0
            if a is None or b is None or n <= 0:
                return None
            return (a - b) / n if self.cfg.label.normalize_per_token else a - b
        rows = []
        for row in scored[1:]:
            ok = bool(row["included_ids"])
            rows.append({"kind": row["kind"], "key": row["key"][0],
                         "aev_ll": row["aev_ll"] if ok else None,
                         "aev_gold": gold_value(row) if ok else None,
                         "gold_delta_sum": (None if not ok or row["logprobs"].get("gold") is None
                                       or neutral["logprobs"].get("gold") is None else
                                       float(row["logprobs"]["gold"]
                                             - neutral["logprobs"]["gold"])),
                         "logprobs": row["logprobs"], "ntokens": row["ntokens"],
                         "text_sha256": texts.get(row["key"][0])})
        result = {"checkpoint_key": key, "variant": "ladder", "task_id": export["task_id"],
                  **built, "references": [r.reference_id for r in refs],
                  "neutral_logprobs": neutral["logprobs"], "neutral_ntokens": neutral["ntokens"],
                  "rows": rows}
        atomic_write_json(self.out_path(key), result)
        return {"levels": len(built["cards"]), "real_f5": sum(r["kind"] == "real_f5"
                                                              for r in rows)}

    # --- item transformations ------------------------------------------------------------------
    def paraphrase(self, item: dict) -> tuple[dict | None, dict]:
        """Paraphrase the model-written fields; cached per (scorer, item)."""
        cache = self.scorer.path("variants", "_paraphrases", f"{item['evidence_id']}.json")
        if cache.exists():
            record = read_json(cache)
        else:
            record = {"evidence_id": item["evidence_id"], "fields": {}}
            for field in ("claim", "expected_if_observed"):
                original = item.get(field) or ""
                if not original.strip():
                    continue
                gen = self.scorer.backend.generate(
                    [{"role": "user", "content": PARAPHRASE_PROMPT.format(text=original)}], None,
                    seed=int(_rank("paraphrase", item["evidence_id"])[:8], 16),
                    temperature=0.0, max_new_tokens=min(400, 2 * len(original) // 3 + 64))
                text = re.sub(r"<think>.*?</think>", "", gen.text, flags=re.S).strip()
                record["fields"][field] = {"original": original, "rewritten": text,
                                           "ok": paraphrase_ok(original, text)}
            atomic_write_json(cache, record)
        fields = record["fields"]
        if not fields or not all(f["ok"] for f in fields.values()):
            return None, record
        new = dict(item)
        for name, f in fields.items():
            new[name] = f["rewritten"]
        return new, record

    def transform(self, export: dict, item: dict) -> tuple[dict | None, dict]:
        if self.variant == "format":
            return item, {}
        if self.variant == "paraphrase":
            return self.paraphrase(item)
        if self.variant in ("placebo_crosstask", "placebo_crosstask_format"):
            donor = self.donor(item, export["task_id"])
            return (donor, {"donor_id": donor["evidence_id"]}) if donor else (None, {})
        if self.variant == "placebo_crosstask_2":
            first = self.donor(item, export["task_id"])
            donor = choose_donor(item, export["task_id"], lambda t: self._repo.get(t, t),
                                 self.donors(), salt=PLACEBO_DRAW2_SALT,
                                 exclude=(first["evidence_id"],) if first else ())
            return ((donor, {"donor_id": donor["evidence_id"],
                             "first_donor_id": first["evidence_id"] if first else None})
                    if donor else (None, {}))
        if self.variant == "placebo_length":
            new = dict(item)
            for field in ("claim", "observed", "expected_if_observed", "location"):
                new[field] = filler_like(item.get(field) or "", self.scorer.count_tokens)
            if not new["claim"]:
                new["claim"] = filler_like("placeholder", self.scorer.count_tokens)
            return new, {}
        raise ValueError(self.variant)

    # --- one checkpoint -----------------------------------------------------------------------
    def work(self, key: str) -> dict:
        export = read_json(self.source / "checkpoints" / f"{key}.json")
        if not export["items"]:
            return {"skipped": "no items"}
        refs = self.references(export)
        if self.variant == "ladder":
            return self.work_ladder(key, export, refs)
        if self.variant == "standard":
            from .aev import label_checkpoint

            result = label_checkpoint(self.scorer.backend, export, refs,
                                      self.cfg.evidence.packet_token_cap,
                                      self.scorer.count_tokens, self.cfg.label.normalize_per_token,
                                      True, focus=True)
            result["variant"] = "standard"
            atomic_write_json(self.out_path(key), result)
            return {"items": len(result["items"])}

        items = [EvidenceItem.model_validate(i) for i in export["items"]]
        if self.variant == "order":
            by_family: dict[str, list[EvidenceItem]] = {}
            for item in items:
                by_family.setdefault(item.family, []).append(item)
            rendered = []
            for subset in all_subsets(sorted(by_family)):
                chosen = [i for f in subset for i in by_family[f]][::-1]
                msgs, included = self._render(export, chosen)
                rendered.append(("family_subset", subset, msgs, included))
            scored = score_rendered(self.scorer.backend, rendered, refs,
                                    self.cfg.label.normalize_per_token)
            result = {"checkpoint_key": key, "variant": "order", "rows": scored}
            atomic_write_json(self.out_path(key), result)
            return {"conditions": len(scored)}

        alt = self.variant in ("format", "placebo_crosstask_format")
        msgs, included = self._render(export, [], alt=alt)
        rendered = [("family_subset", (), msgs, included)]
        meta = []
        for raw in export["items"]:
            new, info = self.transform(export, raw)
            if new is None:
                meta.append({"evidence_id": raw["evidence_id"], "family": raw["family"],
                             "excluded": True, **info})
                continue
            item = EvidenceItem.model_validate({**new, "evidence_id": new["evidence_id"]})
            msgs, included = self._render(export, [item], alt=alt)
            rendered.append(("item_single", (raw["evidence_id"],), msgs, included))
            meta.append({"evidence_id": raw["evidence_id"], "family": raw["family"],
                         "excluded": False, "rendered_id": item.evidence_id,
                         "text_sha256": sha256_text(msgs[-1]["content"]), **info})
        scored = score_rendered(self.scorer.backend, rendered, refs,
                                self.cfg.label.normalize_per_token, focus=True)
        by_id = {r["key"][0]: r for r in scored if r["kind"] == "item_single"}
        for m in meta:
            row = by_id.get(m["evidence_id"])
            m["aev_single"] = row["aev_ll"] if row and row["included_ids"] else None
            m["aev_single_focus"] = row.get("aev_focus") if row and row["included_ids"] else None
        result = {"checkpoint_key": key, "variant": self.variant, "items": meta}
        atomic_write_json(self.out_path(key), result)
        return {"items": len(meta), "excluded": sum(m["excluded"] for m in meta)}

    def run(self) -> dict:
        unit = f"variant:{self.src_cfg.study_id}:{self.variant}"
        return self.scorer.units(unit, self.src.checkpoint_keys(), self.work)


def load_variant(scorer_dir: Path, source_id: str, variant: str) -> dict[str, dict]:
    folder = Path(scorer_dir) / "variants" / source_id / variant
    if not folder.exists():
        return {}
    return {p.stem: read_json(p) for p in sorted(folder.glob("*.json"))}
