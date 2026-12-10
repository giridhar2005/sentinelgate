"""Prepare the pinned public outcome matrix without calling inference providers."""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import dataclass
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any, Literal
from urllib.parse import urlsplit
from urllib.request import urlopen

from tokenizers import Tokenizer

from research.routing.dataset import Example, Outcome, SourceManifest, file_sha256, stable_id
from research.routing.partition import RANGES, Item, assign
from research.routing.research_io import publish_bytes

SOURCE = Path(__file__).with_name("source_manifest.json")
SPLITS = (*(name for _, name in RANGES), "shift")


@dataclass(frozen=True)
class Question:
    item: Item
    options: tuple[str, ...]


def fetch_sources(source: SourceManifest, raw: Path) -> None:
    """Fetch only public pinned files from the checked-in manifest."""
    for asset in source.files:
        destination = raw / asset.path
        if destination.exists():
            continue
        url = urlsplit(asset.url)
        if url.scheme != "https" or url.netloc != "huggingface.co" or "/resolve/" not in url.path:
            raise ValueError("Expected an HTTPS Hugging Face asset URL.")
        with urlopen(asset.url, timeout=120) as response:
            body = response.read(asset.size + 1)
        if len(body) != asset.size or hashlib.sha256(body).hexdigest() != asset.sha256:
            raise ValueError(f"Download checksum or size mismatch for {asset.path}.")
        destination.parent.mkdir(parents=True, exist_ok=True)
        publish_bytes(destination, body)


def verify_sources(source: SourceManifest, raw: Path) -> None:
    for asset in source.files:
        path = raw / asset.path
        if path.stat().st_size != asset.size or file_sha256(path) != asset.sha256:
            raise ValueError(f"Source checksum or size mismatch for {asset.path}.")


def read_question(row: dict[str, Any], source: SourceManifest) -> Question:
    doc = row["doc"]
    qid, parent, origin, subject, question = (
        doc["question_id"],
        doc["question_id_src"],
        doc["src"],
        doc["category"],
        doc["question"],
    )
    if (
        type(qid) is not int
        or qid < 0
        or type(parent) is not int
        or parent < 0
        or not all(isinstance(part, str) and part.strip() for part in (origin, subject, question))
    ):
        raise ValueError("Invalid question identity or prompt.")
    fields = [doc[f"option_{i}"] for i in range(10)]
    options = tuple(option for option in fields if option not in (None, ""))
    if (
        not 2 <= len(options) <= 10
        or tuple(fields[: len(options)]) != options
        or any(not isinstance(option, str) or not option.strip() for option in options)
    ):
        raise ValueError("Invalid or non-contiguous answer options.")
    item = Item(
        stable_id(source.prompt_source, source.language, qid), (origin, parent), subject, question
    )
    return Question(item, options)


def read_outcome(
    row: dict[str, Any],
    path: str,
    line: int,
    tokenizer: Tokenizer,
    source: SourceManifest,
    model: str,
) -> Outcome:
    score = row["exact_match"]
    rendered = row["arguments"]["gen_args_0"]["arg_0"]
    resps = row["resps"]
    if (
        type(score) not in (int, float)
        or score not in (0, 1)
        or row["filter"] != "custom-extract"
        or row["metrics"] != ["exact_match"]
        or not isinstance(rendered, str)
        or not rendered
        or not isinstance(resps, list)
        or len(resps) != 1
        or not isinstance(resps[0], list)
        or len(resps[0]) != 1
        or not isinstance(resps[0][0], str)
    ):
        raise ValueError("Invalid recorded outcome.")
    completion = resps[0][0]
    status: Literal["recorded", "empty_response"] = (
        "recorded" if completion.strip() else "empty_response"
    )
    if status == "empty_response" and score == 1:
        raise ValueError("Empty response cannot have a positive score.")
    inputs, outputs = (
        len(encoded.ids)
        for encoded in tokenizer.encode_batch([rendered, completion], add_special_tokens=False)
    )
    return Outcome(
        source_path=path,
        source_line=line,
        status=status,
        score=1 if score == 1 else 0,
        estimated_input_tokens=inputs,
        estimated_output_tokens=outputs,
        estimated_cost_ns=source.models[model].price_ns_per_token.cost(inputs, outputs),
    )


def prepare(source_path: Path, raw: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError("Use a new prepared dataset directory.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent, prefix=".routing-prepare-") as scratch:
        staged = Path(scratch) / "dataset"
        manifest = _prepare(source_path, raw, staged)
        if output.exists():
            raise FileExistsError("Prepared dataset destination appeared during the run.")
        staged.rename(output)
    return manifest


def _prepare(source_path: Path, raw: Path, output: Path) -> dict[str, Any]:
    source = SourceManifest.model_validate_json(source_path.read_bytes())
    verify_sources(source, raw)
    questions: dict[str, Question] = {}
    outcomes: dict[str, dict[str, Outcome]] = defaultdict(dict)
    run_settings = {}

    for model, config in source.models.items():
        material = json.loads((raw / config.run).read_text())["config"]
        if material["model_args"]["pretrained"] != model:
            raise ValueError("Pinned evaluation run does not match the declared model.")
        run_settings[model] = {
            "backend": material["model"],
            "model_args": material["model_args"],
            "gen_kwargs": material["gen_kwargs"],
            "reported_weights_revision": config.weights_revision,
            "result_metadata_path": config.run,
        }
        tokenizer = Tokenizer.from_file(str(raw / config.tokenizer))
        for path in config.samples:
            with (raw / path).open(encoding="utf-8") as stream:
                for number, line in enumerate(stream, 1):
                    try:
                        row = json.loads(line)
                        question = read_question(row, source)
                        identifier = question.item.request_id
                        if model in outcomes[identifier]:
                            raise ValueError("Duplicate model outcome for the same request.")
                        if questions.setdefault(identifier, question) != question:
                            raise ValueError(
                                "Models disagree about source question content or identity."
                            )
                        outcomes[identifier][model] = read_outcome(
                            row, path, number, tokenizer, source, model
                        )
                    except (ValueError, TypeError, KeyError) as exc:
                        raise ValueError(f"Invalid source record at {path}:{number}.") from exc

    if not questions:
        raise ValueError("No source outcomes were read.")
    assignments = assign(
        [question.item for question in questions.values()],
        seed=source.partition.seed,
        holdout_subject=source.partition.holdout_subject,
        near_threshold=Fraction(str(source.partition.near_duplicate_threshold)),
    )
    split_counts: dict[str, Counter[str]] = {split: Counter() for split in SPLITS}
    split_groups: dict[str, set[str]] = defaultdict(set)
    output.mkdir(parents=True, exist_ok=False)
    for split in SPLITS:
        with (output / f"{split}.jsonl").open("x", encoding="utf-8", newline="\n") as stream:
            for identifier, question in sorted(questions.items()):
                group_id, assigned_split = assignments[identifier]
                if assigned_split != split:
                    continue
                rates = {model: outcomes[identifier].get(model) for model in source.models}
                example = Example(
                    request_id=identifier,
                    group_id=group_id,
                    split=assigned_split,
                    subject=question.item.subject,
                    question=question.item.question,
                    options=list(question.options),
                    outcomes=rates,
                )
                stream.write(example.model_dump_json() + "\n")
                counts = split_counts[split]
                counts["requests"] += 1
                counts[f"subject/{example.subject}"] += 1
                if all(outcome is not None for outcome in rates.values()):
                    counts["paired"] += 1
                for model, outcome in rates.items():
                    status = outcome.status if outcome is not None else "missing"
                    counts[f"outcome/{model}/{status}"] += 1
                split_groups[split].add(group_id)

    with (output / "partitions.jsonl.gz").open("xb") as file:
        with gzip.GzipFile(fileobj=file, filename="", mode="wb", mtime=0) as stream:
            for identifier, (group_id, split) in sorted(assignments.items()):
                entry = {
                    "request_id": identifier,
                    "group_id": group_id,
                    "split": split,
                    "subject": questions[identifier].item.subject,
                }
                stream.write((json.dumps(entry, separators=(",", ":")) + "\n").encode())

    manifest = {
        "schema_version": 1,
        "source_manifest_sha256": file_sha256(source_path),
        "source_revision": source.revision,
        "tokenizers_version": version("tokenizers"),
        "research_use": "offline_public_evaluation_replay",
        "model_roles": source.roles.model_dump(),
        "run_settings": run_settings,
        "partition": source.partition.model_dump(),
        "counts": {
            split: {"groups": len(split_groups[split]), **split_counts[split]} for split in SPLITS
        },
        "files": {path.name: file_sha256(path) for path in sorted(output.iterdir())},
    }
    (output / "dataset_manifest.json").write_text(
        json.dumps(manifest, indent=2, sort_keys=True) + "\n"
    )
    return manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--raw", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument(
        "--download", action="store_true", help="Fetch missing public pinned assets."
    )
    args = parser.parse_args()
    if args.download:
        fetch_sources(SourceManifest.model_validate_json(SOURCE.read_bytes()), args.raw)
    manifest = prepare(SOURCE, args.raw, args.output)
    print(
        json.dumps(
            {split: values.get("requests", 0) for split, values in manifest["counts"].items()}
        )
    )


if __name__ == "__main__":
    main()
