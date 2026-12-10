from __future__ import annotations

import gzip
import itertools
import json
from fractions import Fraction

import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError
from tokenizers import Tokenizer
from tokenizers.models import WordLevel
from tokenizers.pre_tokenizers import Whitespace

from research.routing.dataset import Outcome, TokenPrice, file_sha256
from research.routing.partition import Item, assign, words
from research.routing.prepare import prepare


def test_duplicates_share_one_group_and_entire_group_moves_to_shift():
    question = "A careful analyst asks about the value of an additional fixed observation."
    items = [
        Item("a", ("publication", 1), "math", question),
        Item("b", ("another", 2), "history", question.upper() + "!"),
        Item(
            "c", ("another", 2), "law", "What other question appeared under the same source item?"
        ),
        Item(
            "d",
            ("different", 3),
            "math",
            "A careful analyst asks about the value of an additional fixed observation today.",
        ),
    ]
    result = assign(items, seed=11, holdout_subject="history", near_threshold=Fraction(17, 20))
    assert set(result.values()) == {("a", "shift")}
    assert (
        assign(items[::-1], seed=11, holdout_subject="history", near_threshold=Fraction(17, 20))
        == result
    )


@given(st.lists(st.lists(st.integers(0, 6), min_size=6, max_size=15), min_size=2, max_size=12))
def test_prefix_filter_agrees_with_exhaustive_jaccard(values):
    items = [
        Item(str(i), ("fixture", i), "math", " ".join(f"word{x}" for x in seq))
        for i, seq in enumerate(values)
    ]
    linked = [{i} for i in range(len(items))]
    normal = [words(i.question) for i in items]
    grams = [set(zip(w, w[1:], w[2:], strict=False)) for w in normal]
    for left, right in itertools.combinations(range(len(items)), 2):
        a, b = grams[left], grams[right]
        if normal[left] == normal[right] or (
            min(len(a), len(b)) >= 4 and 2 * len(a & b) >= len(a | b)
        ):
            merged = linked[left] | linked[right]
            for i in merged:
                linked[i] = merged
    result = assign(items, seed=0, holdout_subject="history", near_threshold=Fraction(1, 2))
    assert all(result[str(i)][0] == min(map(str, linked[i])) for i in range(len(items)))


def test_cost_and_label_validation():
    prices = TokenPrice(input=83, output=122)
    assert prices.cost(200, 100) == 28_800
    with pytest.raises(ValueError, match="negative"):
        prices.cost(1, -1)
    with pytest.raises(ValidationError):
        Outcome(
            source_path="fixture",
            source_line=1,
            status="recorded",
            score=True,
            estimated_input_tokens=200,
            estimated_output_tokens=100,
            estimated_cost_ns=28800,
        )


@pytest.fixture
def source_fixture(tmp_path):
    raw = tmp_path / "raw"
    raw.mkdir()
    models = {}
    files = []
    tokenizer = Tokenizer(WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = Whitespace()
    for model in ("cheap", "strong"):
        settings = {
            "tokenizer": f"{model}-tokenizer.json",
            "tokenizer_revision": "test-fixture",
            "run": f"{model}-run.json",
            "samples": [f"{model}-samples.jsonl"],
            "weights_revision": "test-fixture",
            "price_ns_per_token": {"input": 10, "output": 20},
        }
        tokenizer.save(str(raw / settings["tokenizer"]))
        (raw / settings["run"]).write_text(
            json.dumps(
                {
                    "config": {
                        "model_args": {"pretrained": model},
                        "gen_kwargs": {},
                        "model": "test-fixture",
                    }
                }
            )
        )
        records = []
        for i, question in enumerate(
            (
                "How does fictional evidence constrain a claim?",
                "What event occurred in the historical fixture?",
            )
        ):
            if model == "strong" and i == 1:
                continue
            records.append(
                {
                    "doc": {
                        "question_id": i,
                        "question_id_src": i,
                        "src": "fictional-source",
                        "category": "history" if i == 1 else "math",
                        "question": question,
                        **{f"option_{j}": f"choice {j}" if j < 2 else None for j in range(10)},
                        "answer": "fixture-target",
                    },
                    "target": "fixture-target",
                    "exact_match": 1.0,
                    "filter": "custom-extract",
                    "metrics": ["exact_match"],
                    "arguments": {"gen_args_0": {"arg_0": "fixture rendered text"}},
                    "resps": [["fixture omitted answer"]],
                }
            )
        (raw / settings["samples"][0]).write_text(
            "".join(json.dumps(row) + "\n" for row in records)
        )
        for name in (settings["tokenizer"], settings["run"], *settings["samples"]):
            path = raw / name
            files.append(
                {
                    "path": name,
                    "url": f"https://huggingface.co/fixture/resolve/1/{name}",
                    "sha256": file_sha256(path),
                    "size": path.stat().st_size,
                }
            )
        models[model] = settings
    manifest = {
        "schema_version": 1,
        "dataset": "test-fixture",
        "revision": "test-fixture",
        "license": "test-fixture",
        "prompt_source": "test-fixture",
        "prompt_license": "test-fixture",
        "language": "en",
        "models": models,
        "roles": {"cheap": "cheap", "strong": "strong"},
        "files": files,
        "partition": {"seed": 1, "holdout_subject": "history", "near_duplicate_threshold": 0.85},
        "price_scenario": {
            "id": "test-fixture",
            "as_of": "test-fixture",
            "price_source": "test-fixture",
        },
    }
    path = tmp_path / "sources.json"
    path.write_text(json.dumps(manifest))
    return path, raw


def test_prepare_is_reproducible_and_does_not_invent_missing_outcomes(tmp_path, source_fixture):
    source, raw = source_fixture
    a, b = tmp_path / "one", tmp_path / "two"
    first = prepare(source, raw, a)
    second = prepare(source, raw, b)
    assert first == second
    assert first["counts"]["shift"]["outcome/strong/missing"] == 1
    shifted = json.loads((a / "shift.jsonl").read_text())
    assert shifted["outcomes"]["strong"] is None
    assert shifted["outcomes"]["cheap"]["estimated_cost_ns"] == 90
    for file in a.glob("*.jsonl"):
        assert "fixture-target" not in file.read_text()
        assert "fixture omitted answer" not in file.read_text()
        assert "fixture rendered text" not in file.read_text()
    with gzip.open(a / "partitions.jsonl.gz", "rt") as file:
        assert len([json.loads(line) for line in file]) == 2


def test_prepare_rejects_changed_source_before_writing_outputs(tmp_path, source_fixture):
    source, raw = source_fixture
    path = raw / "cheap-samples.jsonl"
    path.write_bytes(path.read_bytes().replace(b"fictional-source", b"fictional-target"))
    output = tmp_path / "unexpected"
    with pytest.raises(ValueError, match="checksum"):
        prepare(source, raw, output)
    assert not output.exists()
