from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("scipy")

from scipy import sparse

from research.routing.features import RoutingPrompt
from research.routing.representation_experiment import WarmEmbeddingCache
from research.routing.representation_fit import encode_request, fit_ridge, matrix_profile
from research.routing.representation_metrics import conditional_information, information_control
from research.routing.representation_plan import registered
from research.routing.representations import (
    Encoding,
    Tfidf,
    check_prompt,
    design,
    lexical,
    neighborhood,
    prepare_raw,
    signature,
)


def test_lexical_normalization_and_boundary_separation():
    left = RoutingPrompt("Which expression agrees with X = 2?", ("10", "4"))
    right = RoutingPrompt("\nWhich expression agrees with x=7?\n", ("18", "9"))
    assert lexical(left, 100, ("word", "char")) == lexical(right, 100, ("word", "char"))
    same = lexical(RoutingPrompt("first", ("second", "third")), 100, ("word",))
    different = lexical(RoutingPrompt("first second", ("third", "third")), 100, ("word",))
    term = signature("first\x1fsecond")
    assert term not in dict(same["word"])
    assert term in dict(different["word"])


def test_equivalent_mathematical_spacing_preserves_lexical_representation():
    spaced = RoutingPrompt("Evaluate x = 2 + 3.", ("5", "4"))
    compact = RoutingPrompt("Evaluate x=2+3.", ("5", "4"))
    assert lexical(spaced, 100, ("word", "char")) == lexical(compact, 100, ("word", "char"))


def test_tfidf_matches_independent_calculation_and_keeps_oov_sparse():
    train = [((11, 2), (12, 1)), ((11, 1),)]
    fitter = Tfidf.fit(train, 2, 1, 3, 100)
    matrix, novelty = fitter.encode([((11, 2), (12, 1), (13, 2)), ((13, 1),)])
    u = 1 + np.log(2)
    v = 1 + np.log(3 / 2)
    norm = np.hypot(u, v)
    assert sparse.isspmatrix_csr(matrix)
    np.testing.assert_allclose(matrix.toarray(), [[u / norm, v / norm], [0, 0]])
    np.testing.assert_allclose(novelty, [1 / 3, 1])


def test_tfidf_vocabulary_fits_training_only_and_enforces_memory_bounds():
    training = [((1, 1),), ((2, 2),)]
    transform = Tfidf.fit(training, 2, 1, 2, 1)
    matrix, _ = transform.encode([((999, 1),)])
    assert matrix.nnz == 0 and 999 not in transform.vocabulary
    with pytest.raises(ValueError, match="frequency"):
        Tfidf.fit(training, 2, 1, 1, 10)
    with pytest.raises(ValueError, match="Sparse lexical representation"):
        transform.encode([((1, 1), (2, 1))])


def test_nonfinite_sparse_and_dense_ridge_are_refused_and_solver_agrees():
    data = np.array([[0.0, 0.0, 2.0], [7.0, 1.0, 0.0], [0.0, 1.0, 2.0], [1.0, 0.0, 0.0]])
    y = np.array([0, 1, -1, 0])
    real = fit_ridge(data, y, 0.1)
    compressed = fit_ridge(sparse.csr_matrix(data), y, 0.1)
    np.testing.assert_allclose(real.coefficients, compressed.coefficients, rtol=0, atol=1e-10)
    assert matrix_profile(sparse.csr_matrix(data))["nnz"] == 6
    data[0, 0] = np.nan
    with pytest.raises(ValueError, match="Nonfinite"):
        fit_ridge(data, y, 0.1)
    with pytest.raises(ValueError, match="finite"):
        fit_ridge(sparse.csr_matrix(data), y, 0.1)


def test_neighborhood_excludes_the_entire_query_group():
    reference = np.array([[1.0, 0.0], [1.0, 0.0], [0.0, 1.0], [0.0, -1.0]])
    row = reference[:1]
    aliases = np.array(["group", "group", "other", "third"])
    transformed = neighborhood(row, np.array(["group"]), reference, aliases)
    # Removing both identical vectors leaves orthogonal neighbors and
    # a zero centroid, whose similarity is defined to be zero.
    np.testing.assert_allclose(transformed, [[1.0, 1.0]])
    outside = neighborhood(row, np.array(["outside"]), reference, aliases)
    np.testing.assert_allclose(outside, [[0.0, 0.5]])
    with pytest.raises(ValueError, match="outside"):
        neighborhood(row, np.array(["group"]), reference[:2], aliases[:2])


def test_padding_and_sparse_serving_parity_with_fit_matrix():
    plan, _ = registered()
    prompts = [
        RoutingPrompt("What makes this result possible?", ("test result", "control result")),
        RoutingPrompt("What makes the other result right?", ("test result", "final value")),
        RoutingPrompt("What result should follow immediately?", ("control result", "final value")),
    ]
    groups = np.array(["a", "b", "c"])
    raw = prepare_raw(prompts, groups, plan)
    encoding = Encoding.fit(raw, np.array([0, 1]), plan)
    batch, _ = encoding.blocks(raw, np.array([2]))
    for name in ("engineered", "structural", "word", "char", "lex_struct"):
        one = encode_request(name, prompts[2], encoding, plan)
        expected = design(name, batch, plan.max_sparse_nnz)
        if sparse.issparse(one):
            np.testing.assert_array_equal(one.toarray(), expected.toarray())
        else:
            np.testing.assert_array_equal(one, expected)


def test_dense_projection_is_fold_local_and_single_request_matches_batch():
    plan, _ = registered()
    prompts = [
        RoutingPrompt(f"Which option from item {i} is useful?", ("left", "right")) for i in range(4)
    ]
    vectors = np.eye(4)
    groups = np.asarray(["one", "two", "three", "held"])
    raw = prepare_raw(prompts, groups, plan, vectors)
    transform = Encoding.fit(raw, np.arange(3), plan)
    assert transform.dense is not None and transform.reduced is not None
    np.testing.assert_allclose(transform.dense.mean, [1 / 3, 1 / 3, 1 / 3, 0])
    assert transform.reduced.basis is not None
    assert transform.reduced.basis.shape == (3, 4)
    batch, _ = transform.blocks(raw, np.array([3]))
    for name in ("dense", "dense_neighborhood", "dense_pca", "hybrid"):
        one = encode_request(name, prompts[3], transform, plan, dense_vector=vectors[3])
        expected = design(name, batch, plan.max_sparse_nnz)
        if sparse.issparse(one):
            np.testing.assert_allclose(one.toarray(), expected.toarray(), atol=1e-12)
        else:
            np.testing.assert_allclose(one, expected, atol=1e-12)


def test_conditional_information_controls_for_a_redundant_feature():
    conditioning = np.array([0, 0, 0, 0, 1, 1, 1, 1])
    signed = np.array([-1, -1, 1, 1, -1, -1, 1, 1])
    assert conditional_information(conditioning, signed, conditioning) == pytest.approx(0)
    assert conditional_information(signed, signed, conditioning) == pytest.approx(1)
    control = information_control(signed, signed, conditioning, 20, 4)
    assert control == information_control(signed, signed, conditioning, 20, 4)
    assert control["centered_bits"] > 0


def test_invalid_inputs_do_not_begin_feature_computation():
    with pytest.raises(ValueError, match="bounded"):
        check_prompt(RoutingPrompt("q" * 12, ("a", "b")), 12)
    with pytest.raises(ValueError, match="nonempty"):
        check_prompt(RoutingPrompt("q", ("a", "  ")), 12)


def test_warm_dense_path_refuses_missing_or_corrupt_entries(tmp_path: Path):
    cache = WarmEmbeddingCache(tmp_path, "representation-schema")
    with pytest.raises(ValueError, match="missing"):
        cache.read(["example"])
    sample = np.zeros((1, 384), dtype=np.float32)
    sample[0, 2] = 1
    cache.write(["example"], sample)
    np.testing.assert_array_equal(cache.read(["example"]), sample)
    entry = next(tmp_path.glob("*.bin"))
    entry.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="missing"):
        cache.read(["example"])


def test_convex_frontier_ignores_dominated_points_and_allows_mixing():
    from research.routing.representation_tradeoffs import maximum_at_budget

    # The equal-cost second and third vertices have different value.
    # The high endpoint can mix with the first vertex to beat both at price 2.
    costs = np.asarray([[1.0, 2.0, 2.0, 4.0], [1.0, 2.0, 2.0, 4.0]])
    quality = np.asarray([[0.4, 0.45, 0.5, 1.0], [0.4, 0.45, 0.5, 1.0]])
    grid = maximum_at_budget(costs, quality, np.asarray([2.0, 0.5]))
    assert grid[0] == pytest.approx(0.6)
    assert np.isnan(grid[1])
