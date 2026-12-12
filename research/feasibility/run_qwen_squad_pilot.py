"""Bounded, non-confirmatory CPU feasibility run for pinned Qwen2.5 models.

Artifacts derived from SQuAD remain CC BY-SA 4.0. This script records genuine
model output, but it does not produce human labels or validate Phase 4C-R.
"""

from __future__ import annotations

import argparse
import gc
import hashlib
import json
import os
import platform
import shutil
import time
import urllib.request
from pathlib import Path
from typing import Any

import torch
from huggingface_hub import HfApi, snapshot_download
from transformers import AutoModelForCausalLM, AutoTokenizer, GenerationConfig

ROOT = Path(__file__).resolve().parents[2]
PAIR = ROOT / "docs/audit/artifacts/phase-xr/new-routing-pair-v2.json"
SQUAD_URL = "https://rajpurkar.github.io/SQuAD-explorer/dataset/train-v2.0.json"
SQUAD_ATTRIBUTION = (
    "Rajpurkar, Pranav, Jian Zhang, Konstantin Lopyrev, and Percy Liang. "
    "‘Know What You Don’t Know: Unanswerable Questions for SQuAD.’ ACL 2018. "
    "https://aclanthology.org/P18-2124/. Dataset: https://rajpurkar.github.io/SQuAD-explorer/. "
    "Creative Commons Attribution-ShareAlike 4.0 International (CC BY-SA 4.0)."
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def verify_capacity() -> dict[str, Any]:
    memory = shutil.disk_usage(os.environ.get("RUNNER_TEMP", "/tmp"))
    ram_kib = int(
        next(
            line.split()[1]
            for line in Path("/proc/meminfo").read_text().splitlines()
            if line.startswith("MemTotal:")
        )
    )
    cpus = os.cpu_count() or 1
    capacity = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "cpu_count": cpus,
        "ram_bytes": ram_kib * 1024,
        "free_disk_bytes": memory.free,
    }
    if ram_kib * 1024 < 12 * 1024**3 or memory.free < 10 * 1024**3 or cpus < 2:
        raise RuntimeError(f"Hosted runner is below the published feasibility envelope: {capacity}")
    return capacity


def verify_model_metadata(arm: dict[str, Any]) -> None:
    info = HfApi().model_info(arm["repo"], revision=arm["revision"], files_metadata=True)
    if (info.card_data or {}).get("license") != "apache-2.0":
        raise RuntimeError(f"Upstream model license metadata changed for {arm['repo']}")
    upstream = {item.rfilename: item for item in info.siblings}
    for name, expected in arm["files"].items():
        item = upstream.get(name)
        if item is None or item.size != expected["bytes"]:
            raise RuntimeError(f"Upstream file metadata changed: {arm['repo']}:{name}")
        if name == "model.safetensors" and (
            item.lfs is None or item.lfs.sha256 != expected["sha256"]
        ):
            raise RuntimeError(f"Upstream weight LFS digest changed: {arm['repo']}")


def examples(data: dict[str, Any], limit: int) -> list[dict[str, Any]]:
    groups: dict[tuple[str, int], list[dict[str, Any]]] = {}
    for article in data["data"]:
        for paragraph_index, paragraph in enumerate(article["paragraphs"]):
            for qa in paragraph["qas"]:
                answerable = not qa["is_impossible"]
                answers = qa["answers"]
                if answerable and not answers:
                    continue
                groups.setdefault((article["title"], paragraph_index), []).append(
                    {
                        "article": article["title"],
                        "paragraph": paragraph_index,
                        "qa_id": qa["id"],
                        "context": paragraph["context"],
                        "question": qa["question"],
                        "answers": [answer["text"] for answer in answers],
                        "is_impossible": not answerable,
                    }
                )
    # Pair questions from one source paragraph; choose groups by stable hashes.
    candidate_groups = []
    for (title, paragraph_index), rows in groups.items():
        rows.sort(key=lambda row: hashlib.sha256(row["qa_id"].encode()).hexdigest())
        positives = [row for row in rows if not row["is_impossible"]]
        negatives = [row for row in rows if row["is_impossible"]]
        if positives and negatives:
            pair = [positives[0], negatives[0]]
        elif len(positives) >= 2:
            pair = positives[:2]
        else:
            continue
        identity = f"{title}\0{paragraph_index}"
        candidate_groups.append((hashlib.sha256(identity.encode()).hexdigest(), pair))
    candidate_groups.sort(key=lambda item: item[0])
    selected: list[dict[str, Any]] = []
    used_articles: set[str] = set()
    for _, pair in candidate_groups:
        title = pair[0]["article"]
        if title in used_articles:
            continue
        selected.extend(pair)
        used_articles.add(title)
        if len(selected) >= limit:
            break
    return selected[:limit]


def answer_contract_matches(response: str, references: list[str]) -> bool:
    normalized_response = " ".join(response.casefold().split())
    return any(
        " ".join(reference.casefold().split()) in normalized_response
        for reference in references
        if reference.strip()
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-limit", type=int, default=6)
    parser.add_argument("--examples", type=int, default=8)
    args = parser.parse_args()
    if not 1 <= args.model_limit <= 6 or not 2 <= args.examples <= 12:
        raise ValueError("bounded pilot limits are model_limit 1..6 and examples 2..12")
    capacity = verify_capacity()
    pair = json.loads(PAIR.read_text())
    if platform.python_version() != pair["runtime"]["python"]:
        raise RuntimeError(
            f"Expected Python {pair['runtime']['python']}, got {platform.python_version()}"
        )
    source = Path(os.environ.get("RUNNER_TEMP", "/tmp")) / "train-v2.0.json"
    with urllib.request.urlopen(SQUAD_URL, timeout=60) as response, source.open("wb") as output:
        shutil.copyfileobj(response, output)
    source_hash = sha256(source)
    data = json.loads(source.read_text())
    selected = examples(data, args.examples)
    if len(selected) != args.examples:
        raise RuntimeError("SQuAD pilot source did not yield the requested bounded sample")

    runtime = pair["runtime"]
    torch.set_num_threads(runtime["threads"])
    torch.manual_seed(runtime["seed"])
    results = []
    cache_dir = Path(os.environ.get("HF_HOME", str(Path.home() / ".cache/huggingface")))
    for role in ("cheap", "strong")[: args.model_limit]:
        arm = pair["arms"][role]
        verify_model_metadata(arm)
        local = Path(
            snapshot_download(
                repo_id=arm["repo"],
                revision=arm["revision"],
                cache_dir=cache_dir,
                allow_patterns=list(arm["files"]),
            )
        )
        for name, expected in arm["files"].items():
            path = local / name
            if path.stat().st_size != expected["bytes"] or sha256(path) != expected["sha256"]:
                raise RuntimeError(
                    f"Downloaded model file failed pinned digest verification: {name}"
                )
        tokenizer = AutoTokenizer.from_pretrained(
            local, local_files_only=True, trust_remote_code=False
        )
        model = AutoModelForCausalLM.from_pretrained(
            local,
            local_files_only=True,
            trust_remote_code=False,
            dtype=getattr(torch, runtime["dtype"]),
            low_cpu_mem_usage=True,
            attn_implementation="eager",
        ).eval()
        generation_config = GenerationConfig.from_model_config(model.config)
        # The pilot uses greedy decoding. Normalize sampling-only values found
        # in upstream generation configs so they cannot imply sampled behavior
        # or emit misleading warnings when do_sample=False.
        generation_config.do_sample = False
        generation_config.num_beams = runtime["num_beams"]
        generation_config.temperature = 1.0
        generation_config.top_p = 1.0
        generation_config.top_k = 50
        generations = []
        for row in selected:
            messages = [
                {
                    "role": "system",
                    "content": "Answer the question using only the supplied passage. Give a concise answer; if the passage cannot answer, say unanswerable.",
                },
                {
                    "role": "user",
                    "content": f"Passage:\n{row['context']}\n\nQuestion: {row['question']}",
                },
            ]
            encoded = tokenizer.apply_chat_template(
                messages,
                add_generation_prompt=True,
                return_tensors="pt",
                return_dict=True,
                truncation=True,
                max_length=runtime["max_input_tokens"],
            )
            started = time.monotonic()
            with torch.inference_mode():
                generated = model.generate(
                    **encoded,
                    max_new_tokens=runtime["max_new_tokens"],
                    generation_config=generation_config,
                    pad_token_id=tokenizer.eos_token_id,
                )
            elapsed = time.monotonic() - started
            response = tokenizer.decode(
                generated[0, encoded["input_ids"].shape[1] :], skip_special_tokens=True
            ).strip()
            normalized = " ".join(response.casefold().strip(" .,!?:;\t\n").split())
            references = [
                " ".join(answer.casefold().strip(" .,!?:;\t\n").split())
                for answer in row["answers"]
            ]
            generations.append(
                {
                    "question_id": row["qa_id"],
                    "article_group": hashlib.sha256(row["article"].encode()).hexdigest(),
                    "paragraph_group": f"{hashlib.sha256(row['article'].encode()).hexdigest()}:{row['paragraph']}",
                    "question": row["question"],
                    "cached_response": response,
                    "reference_answers": row["answers"],
                    "unanswerable": row["is_impossible"],
                    "exact_reference_match": (normalized in references)
                    if references
                    else normalized in {"unanswerable", "not answerable"},
                    "inference_seconds": elapsed,
                    "label_kind": "automatic_reference_agreement_not_human_review",
                }
            )
        pairs = []
        for cached in generations:
            same_source = [
                candidate
                for candidate in generations
                if candidate["paragraph_group"] == cached["paragraph_group"]
                and candidate["question_id"] != cached["question_id"]
            ]
            for candidate in same_source:
                origin_matches = answer_contract_matches(
                    cached["cached_response"], cached["reference_answers"]
                )
                candidate_answers = candidate["reference_answers"]
                target_disjoint = candidate["unanswerable"] or not set(
                    " ".join(value.casefold().split()) for value in cached["reference_answers"]
                ).intersection(" ".join(value.casefold().split()) for value in candidate_answers)
                pairs.append(
                    {
                        "cached_question_id": cached["question_id"],
                        "candidate_question_id": candidate["question_id"],
                        "origin_group": cached["article_group"],
                        "paragraph_group": cached["paragraph_group"],
                        "cached_request": cached["question"],
                        "candidate_request": candidate["question"],
                        "cached_response": cached["cached_response"],
                        "transformation": "unanswerable"
                        if candidate["unanswerable"]
                        else "changed_answer_contract",
                        "automated_reference_label": (
                            "deterministic_wrong_hit_for_changed_contract"
                            if origin_matches and target_disjoint
                            else "unresolved_requires_independent_human_review"
                        ),
                        "label_basis": "exact_reference_contract_only_not_prompt_equivalence",
                        "human_review_required": True,
                    }
                )
        for record in generations:
            bucket = int(record["article_group"][:8], 16) % 100
            record["development_partition"] = (
                "train" if bucket < 60 else "calibration" if bucket < 80 else "pilot_eval"
            )
        pairs.sort(
            key=lambda row: (
                row["origin_group"],
                row["cached_question_id"],
                row["candidate_question_id"],
            )
        )
        del model, tokenizer
        gc.collect()
        results.append(
            {
                "role": role,
                "repo": arm["repo"],
                "revision": arm["revision"],
                "files_sha256": {name: meta["sha256"] for name, meta in arm["files"].items()},
                "generations": generations,
                "hard_negative_pairs": pairs,
            }
        )

    report = {
        "schema": 1,
        "study": "separate_qwen2_5_zero_cost_feasibility_v2",
        "evidence_class": "development_feasibility_only_not_independent_validation",
        "source": {
            "url": SQUAD_URL,
            "sha256": source_hash,
            "attribution": SQUAD_ATTRIBUTION,
            "license": "CC-BY-SA-4.0",
            "license_notice": "SQuAD-derived question/answer artifacts remain attributed ShareAlike derivatives.",
        },
        "capacity": capacity,
        "runtime": {
            "torch": torch.__version__,
            "threads": torch.get_num_threads(),
            "dtype": "float32",
            "sampling": False,
            "max_new_tokens": 32,
        },
        "models": results,
        "limitations": [
            "At most 12 source-grouped examples per run.",
            "Exact reference agreement is not human review or comprehensive answer correctness.",
            "No source-disjoint confirmatory cohort, six-subject routing gates, independent custodian, or owner-ratified compute envelope is present.",
            "Outputs cannot validate the frozen historical routing candidate or activate learned routing/cache behavior.",
        ],
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")


if __name__ == "__main__":
    main()
