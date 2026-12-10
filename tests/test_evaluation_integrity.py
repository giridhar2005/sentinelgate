from __future__ import annotations

import asyncio

import pytest
from hypothesis import given
from hypothesis import strategies as st

from sentinelgate.services.evaluation import (
    EvaluationProvenance,
    ModelIdentity,
    Outcome,
    evaluate,
    exact_match,
    judge_preference,
)


def provenance(identifier, method="judge_preference_v1"):
    return EvaluationProvenance(
        dataset="questions",
        dataset_version="v1",
        sample_id=identifier,
        run_id="run-v1",
        evaluation_config="config-v1",
        rubric_version="rubric-v1",
        method=method,
        primary=ModelIdentity(name="primary", revision="rev-2"),
        candidate=ModelIdentity(name="candidate", revision="rev-3"),
        judge=ModelIdentity(name="judge", revision="rev-1")
        if method == "judge_preference_v1"
        else None,
    )


def completion(text, finish="stop"):
    return {"choices": [{"finish_reason": finish, "message": {"content": text}}]}


@given(st.integers().filter(lambda score: not 1 <= score <= 10))
def test_out_of_range_scores_never_turn_into_labels(score):
    assert judge_preference(completion(f'{{"score": {score}}}')).outcome == Outcome.INVALID


@pytest.mark.parametrize(
    "body",
    [
        None,
        {},
        completion(None),
        completion("Score: 9"),
        completion('{"score":true}'),
        completion('{"score":1.0}'),
        completion('{"score":1,"score":10}'),
        completion('{"score":9,"abstain":true}'),
        completion('{"score":10}', "length"),
        completion('{"score":10}', None),
        completion('{"score":10}{"score":10}'),
    ],
)
def test_incomplete_or_ambiguous_judgments_have_no_score(body):
    result = judge_preference(body)
    assert result.outcome == Outcome.INVALID and result.score is None


def test_validity_and_abstention():
    assert exact_match("a", "a").score == 1
    assert exact_match("a", "A").score == 0
    assert exact_match("a", None).outcome == Outcome.INVALID
    assert judge_preference(completion('{"score": 10}')).score == 10
    assert judge_preference(completion('{"abstain": true}')).outcome == Outcome.ABSTAINED


def test_exports_every_outcome_in_chronological_snapshot(test_app):
    client, app = test_app
    manager = app.state.evals
    scores = ['{"score":1}', '{"abstain":true}', "malformed", '{"score":10}']
    for i, score in enumerate(scores):
        manager.record_evaluation(provenance(str(i)), judge_preference(completion(score)))
    first = client.get("/v1/evals/export", params={"limit": 2}).json()
    assert [item["outcome"] for item in first["dataset"]] == ["valid", "abstained"]
    assert first["dataset"][0]["score"] == 1
    assert first["dataset"][0]["provenance"]["candidate"]["revision"] == "rev-3"
    assert first["dataset"][1]["parity_win"] is None

    manager.record_evaluation(provenance("later"), judge_preference(completion('{"score":8}')))
    second = client.get(
        "/v1/evals/export",
        params={
            "limit": 2,
            "after_id": first["next_after_id"],
            "through_id": first["through_id"],
        },
    ).json()
    assert [item["outcome"] for item in second["dataset"]] == ["invalid", "valid"]
    assert second["dataset"][1]["parity_win"] is True
    assert second["next_after_id"] is None
    assert manager.record_evaluation(provenance("0"), judge_preference(completion(scores[0]))) == 1
    with pytest.raises(ValueError, match="Conflicting outcome"):
        manager.record_evaluation(provenance("0"), judge_preference(completion(scores[3])))


@pytest.mark.asyncio
async def test_timeout_failure_and_cancellation_are_recorded(test_app):
    _, app = test_app
    manager = app.state.evals
    started = asyncio.Event()

    async def hang():
        started.set()
        await asyncio.Event().wait()

    async def fail():
        raise RuntimeError("private fixture content")

    first = await evaluate(provenance("timeout"), hang, manager.record_evaluation, timeout=0)
    second = await evaluate(provenance("failure"), fail, manager.record_evaluation, timeout=10)
    started.clear()
    task = asyncio.create_task(
        evaluate(provenance("cancel"), hang, manager.record_evaluation, timeout=10)
    )
    await started.wait()
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert [first.outcome, second.outcome] == [Outcome.TIMED_OUT, Outcome.FAILED]
    records = manager.export_evaluations()["dataset"]
    assert [result["reason_code"] for result in records] == [
        "deadline",
        "execution_failed",
        "cancelled",
    ]
    assert all(result["score"] is None for result in records)
    assert "private fixture content" not in str(records)
