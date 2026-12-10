import ast
import math
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st

from research.routing.confirmation_eval import frozen_scorer
from research.routing.features import RoutingPrompt as ResearchPrompt
from research.routing.features import engineered as research_features
from sentinelgate.services import observation_features
from sentinelgate.services.observation_artifact import CANDIDATE_SHA256, load_artifact
from sentinelgate.services.observation_features import engineered, parse_prompt
from sentinelgate.services.observation_score import SignedRidge

CANDIDATE = Path("research/routing/artifacts/phase4br4/candidate.json")
RUNTIME = SignedRidge.compile(load_artifact(CANDIDATE, CANDIDATE_SHA256))
REFERENCE = frozen_scorer()


def test_feature_snapshot_has_identical_syntax() -> None:
    names = {"ENGINEERED_FIELDS", "_CODE", "_MATH", "RoutingPrompt", "engineered"}

    def definitions(path):
        return {
            ast.dump(n)
            for n in ast.parse(Path(path).read_text()).body
            if (
                isinstance(n, (ast.ClassDef, ast.FunctionDef))
                and n.name in names
                or isinstance(n, ast.Assign)
                and any(isinstance(t, ast.Name) and t.id in names for t in n.targets)
            )
        }

    assert len(definitions(observation_features.__file__)) == len(names)
    assert definitions(observation_features.__file__) == definitions("research/routing/features.py")


@given(st.text(alphabet="abc089?±√ \n;é", min_size=1, max_size=1000).filter(str.strip))
def test_features_scores_and_decisions_match_frozen_reference(stem: str) -> None:
    options = ("Café", "class {value}")
    prompt = ResearchPrompt(stem, options)
    vector = engineered(parse_prompt(prompt.text))
    np.testing.assert_array_equal(vector, research_features(prompt))
    expected = REFERENCE.predict(vector[None, :])[0][0]
    assert RUNTIME.score(vector) == pytest.approx(expected, abs=2e-15)
    assert RUNTIME.cutoff.decide(RUNTIME.score(vector)) == REFERENCE.route(prompt, 0)


def test_independent_dot_product_and_thread_safety() -> None:
    features = np.arange(12, dtype=np.float64)
    expected = RUNTIME.intercept + math.fsum(
        (item - center) / scale * weight
        for item, center, scale, weight in zip(
            features, RUNTIME.mean, RUNTIME.scale, RUNTIME.slopes, strict=True
        )
    )
    with ThreadPoolExecutor(max_workers=16) as workers:
        scores = list(workers.map(RUNTIME.score, [features] * 128))
    assert scores == pytest.approx([expected] * 128, abs=2e-15)
    with pytest.raises(ValueError):
        RUNTIME.mean.setflags(write=True)
    features[0] = np.nan
    with pytest.raises(ValueError, match="Invalid"):
        RUNTIME.score(features)
