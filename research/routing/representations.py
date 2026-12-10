"""Bounded request-only representations and fit-local feature transforms."""

from __future__ import annotations

import hashlib
import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from typing import Literal, TypeAlias

import numpy as np
from scipy import sparse

from research.routing.benefit_model import Design
from research.routing.features import RoutingPrompt, engineered
from research.routing.representation_plan import RepresentationPlan

Channel = Literal["word", "char"]
Counts = tuple[tuple[int, int], ...]
Matrix: TypeAlias = np.ndarray | sparse.csr_matrix
_WORD = re.compile(r"[^\W_]+")
_DECIMAL = re.compile(r"\d+")
_MATH = re.compile(r"[=<>±×÷√∑∫≤≥≠∞^]|\\(?:frac|sqrt|sum|int|theta|alpha)\b")
_NUMBER = re.compile(r"\b\d+(?:[.,]\d+)*(?:e[+\-]?\d+)?", re.I)
_CODE = re.compile(r"```|[{}\[\];]|\b(?:class|function|def|return|SELECT|import)\b")
_STOPS = re.compile(r"[.,;:?!()\[\]{}]")
STRUCTURE_FIELDS = (
    "word_type_share",
    "mean_word_length",
    "math_operator_rate",
    "numeric_expression_rate",
    "code_marker_rate",
    "uppercase_share",
    "non_ascii_share",
    "letter_share",
    "punctuation_share",
    "option_count_spread_ratio",
    "option_word_length_cv",
    "option_numeric_share",
    "duplicate_option_share",
    "formatted_line_rate",
)


def check_prompt(prompt: RoutingPrompt, max_chars: int) -> None:
    fields = (prompt.question, *prompt.options)
    if (
        not all(isinstance(field, str) and field.strip() for field in fields)
        or sum(map(len, fields)) > max_chars
    ):
        raise ValueError("Representation input must have nonempty bounded text fields.")


def signature(term: str) -> int:
    return int.from_bytes(hashlib.blake2b(term.encode(), digest_size=8).digest(), "big")


def lexical(
    prompt: RoutingPrompt, limit: int, channels: tuple[Channel, ...]
) -> dict[Channel, Counts]:
    words: Counter[int] = Counter()
    characters: Counter[int] = Counter()
    remaining = limit
    for text in (prompt.question, *prompt.options):
        if remaining <= 0:
            break
        segment = text[:remaining]
        normalized = unicodedata.normalize("NFKC", segment).casefold()[:remaining]
        remaining -= max(len(segment), len(normalized))
        tokens = _WORD.findall(_DECIMAL.sub("0", normalized))
        if "word" in channels:
            words.update(signature(token) for token in tokens)
            words.update(
                signature(a + "\x1f" + b) for a, b in zip(tokens, tokens[1:], strict=False)
            )
        if "char" in channels:
            for token in tokens:
                padded = "^" + token + "$"
                for width in (3, 4):
                    characters.update(
                        signature(padded[i : i + width]) for i in range(len(padded) - width + 1)
                    )
    store = {"word": words, "char": characters}
    return {channel: tuple(sorted(store[channel].items())) for channel in channels}


def structure(prompt: RoutingPrompt, base: np.ndarray) -> np.ndarray:
    text = "\n".join((prompt.question, *prompt.options))
    words = _WORD.findall(text.casefold())
    option_lengths = np.asarray(
        [len(_WORD.findall(option)) for option in prompt.options], dtype=float
    )
    word_count = max(len(words), 1)
    chars = max(len(text), 1)
    extras = [
        len(set(words)) / word_count,
        sum(map(len, words)) / word_count,
        len(_MATH.findall(text)) / word_count,
        len(_NUMBER.findall(text)) / word_count,
        len(_CODE.findall(text)) / word_count,
        sum(char.isupper() for char in text) / chars,
        sum(not char.isascii() for char in text) / chars,
        sum(char.isalpha() for char in text) / chars,
        len(_STOPS.findall(text)) / chars,
        float((option_lengths.max() - option_lengths.min()) / max(option_lengths.mean(), 1.0)),
        float(option_lengths.std() / max(option_lengths.mean(), 1.0)),
        sum(_NUMBER.search(option) is not None for option in prompt.options) / len(prompt.options),
        1.0 - len({option.strip().casefold() for option in prompt.options}) / len(prompt.options),
        (text.count("\n") + text.count("\t")) / word_count,
    ]
    return np.r_[base, extras]


@dataclass(frozen=True)
class Tfidf:
    vocabulary: dict[int, int]
    idf: np.ndarray
    max_nnz: int

    @classmethod
    def fit(cls, rows: list[Counts], size: int, min_df: int, max_terms: int, max_nnz: int) -> Tfidf:
        if not rows:
            raise ValueError("TF-IDF requires training documents.")
        frequency: Counter[int] = Counter()
        for row in rows:
            frequency.update(term for term, _ in row)
            if len(frequency) > max_terms:
                raise ValueError("Training document-frequency table exceeds its registered bound.")
        selected = sorted(((-count, term) for term, count in frequency.items() if count >= min_df))[
            :size
        ]
        vocabulary = {term: position for position, (_, term) in enumerate(selected)}
        idf = np.array([1 + np.log((len(rows) + 1) / (1 - count)) for count, _ in selected])
        return cls(vocabulary, idf, max_nnz)

    def encode(self, rows: list[Counts]) -> tuple[sparse.csr_matrix, np.ndarray]:
        indices = []
        values: list[float] = []
        boundaries = [0]
        novelty = []
        for row in rows:
            unknown = 0
            norm = 0.0
            start = len(values)
            for term, count in row:
                index = self.vocabulary.get(term)
                if index is None:
                    unknown += 1
                else:
                    value = (1.0 + math.log(count)) * float(self.idf[index])
                    indices.append(index)
                    values.append(value)
                    norm += value * value
            stop = len(values)
            if stop > self.max_nnz:
                raise ValueError("Sparse lexical representation exceeds its registered bound.")
            if norm:
                scale = 1 / math.sqrt(norm)
                for k in range(start, stop):
                    values[k] *= scale
            boundaries.append(stop)
            novelty.append(unknown / len(row) if row else 0.0)
        matrix = sparse.csr_matrix(
            (
                np.asarray(values, dtype=float),
                np.asarray(indices, dtype=np.int32),
                np.asarray(boundaries),
            ),
            shape=(len(rows), len(self.idf)),
        )
        return matrix, np.asarray(novelty)


@dataclass(frozen=True)
class DenseProjection:
    mean: np.ndarray
    basis: np.ndarray | None
    scale: float
    retained_energy: float

    @classmethod
    def fit(cls, values: np.ndarray, components: int | None = None) -> DenseProjection:
        if (
            values.ndim != 2
            or not len(values)
            or not values.shape[1]
            or not np.isfinite(values).all()
        ):
            raise ValueError("Dense transform needs a nonempty finite training matrix.")
        mean = values.mean(axis=0)
        centered = values - mean
        basis = None
        fraction = 1.0
        if components is not None:
            if components < 1:
                raise ValueError("PCA requires a positive dimension.")
            _, singular, right = np.linalg.svd(centered, full_matrices=False)
            basis = right[:components].copy()
            fraction = float(np.sum(singular[:components] ** 2) / max(1e-30, np.sum(singular**2)))
            indices = np.abs(basis).argmax(axis=1)
            signs = np.sign(basis[np.arange(len(basis)), indices])
            basis *= signs[:, None]
            centered = centered @ basis.T
        scale = float(np.sqrt(np.mean(np.sum(centered**2, axis=1)) / 12))
        return cls(mean, basis, scale if scale > 1e-12 else 1.0, fraction)

    def apply(self, values: np.ndarray) -> np.ndarray:
        centered = values - self.mean
        return (centered @ self.basis.T if self.basis is not None else centered) / self.scale


def neighborhood(
    query: np.ndarray, groups: np.ndarray, references: np.ndarray, reference_groups: np.ndarray
) -> np.ndarray:
    """Cosine distance from training centroid and mean of eligible five nearest neighbors."""
    if (
        query.ndim != 2
        or references.ndim != 2
        or query.shape[1] != references.shape[1]
        or len(references) == 0
        or len(references) > 600
        or groups.shape != (len(query),)
        or reference_groups.shape != (len(references),)
        or not np.isfinite(query).all()
        or not np.isfinite(references).all()
        or not np.allclose(np.linalg.norm(query, axis=1), 1, atol=1e-5)
        or not np.allclose(np.linalg.norm(references, axis=1), 1, atol=1e-5)
    ):
        raise ValueError("Neighborhood requires bounded normalized vectors and aligned groups.")
    output = np.empty((len(query), 2))
    total = references.sum(axis=0)
    for first in range(0, len(query), 64):
        stop = min(first + 64, len(query))
        values = query[first:stop]
        blocked = groups[first:stop, None] == reference_groups
        available = (~blocked).sum(axis=1)
        if np.any(available < 1):
            raise ValueError("Neighborhood has no reference outside the current group.")
        cosine = values @ references.T
        cosine[blocked] = -np.inf
        k = min(5, len(references))
        nearest = np.partition(cosine, -k, axis=1)[:, -k:]
        valid = np.isfinite(nearest)
        near = np.where(valid, nearest, 0).sum(axis=1) / np.minimum(available, k)
        centroid = total - blocked.astype(float) @ references
        norm = np.linalg.norm(centroid, axis=1)
        similarity = np.divide(
            np.sum(values * centroid, axis=1), norm, out=np.zeros_like(norm), where=norm > 1e-12
        )
        output[first:stop] = 1 - np.column_stack((similarity.clip(-1, 1), near.clip(-1, 1)))
    return output


@dataclass(frozen=True)
class Raw:
    base: np.ndarray
    structure: np.ndarray
    word: list[Counts]
    char: list[Counts]
    dense: np.ndarray | None
    groups: np.ndarray


@dataclass(frozen=True)
class Encoding:
    base: Design
    structure_scale: Design
    word: Tfidf
    char: Tfidf
    dense: DenseProjection | None
    reduced: DenseProjection | None
    neighborhood_scale: Design | None
    reference_vectors: np.ndarray | None
    reference_groups: np.ndarray

    @classmethod
    def fit(cls, raw: Raw, indices: np.ndarray, plan: RepresentationPlan) -> Encoding:
        word_vec = Tfidf.fit(
            [raw.word[i] for i in indices],
            plan.word_vocab,
            plan.min_df,
            plan.max_vocab_training_terms,
            plan.max_sparse_nnz,
        )
        char_vec = Tfidf.fit(
            [raw.char[i] for i in indices],
            plan.char_vocab,
            plan.min_df,
            plan.max_vocab_training_terms,
            plan.max_sparse_nnz,
        )
        groups = raw.groups[indices]
        vectors = raw.dense[indices] if raw.dense is not None else None
        dense = projection = local_scale = None
        if vectors is not None:
            dense = DenseProjection.fit(vectors)
            projection = DenseProjection.fit(vectors, plan.pca_components)
            local_scale = Design.fit(neighborhood(vectors, groups, vectors, groups))
        return cls(
            Design.fit(raw.base[indices]),
            Design.fit(raw.structure[indices]),
            word_vec,
            char_vec,
            dense,
            projection,
            local_scale,
            vectors,
            groups,
        )

    def blocks(
        self, raw: Raw, indices: np.ndarray
    ) -> tuple[dict[str, Matrix], dict[str, np.ndarray]]:
        groups = raw.groups[indices]
        base = self.base.apply(raw.base[indices], groups)
        extended = self.structure_scale.apply(raw.structure[indices], groups)
        extended *= np.sqrt(12 / extended.shape[1])
        word, word_oov = self.word.encode([raw.word[i] for i in indices])
        char, char_oov = self.char.encode([raw.char[i] for i in indices])
        values: dict[str, Matrix] = {
            "engineered": base,
            "structural": extended,
            "word": word,
            "char": char,
        }
        diagnostics = {"word_oov_share": word_oov, "char_oov_share": char_oov}
        if raw.dense is not None:
            extra = self.dense_blocks(raw.dense[indices], groups)
            values.update(extra)
            diagnostics["centroid_distance_train_z"] = extra["neighborhood"][:, 0]
            diagnostics["nearest5_distance_train_z"] = extra["neighborhood"][:, 1]
        return values, diagnostics

    def dense_blocks(self, vectors: np.ndarray, groups: np.ndarray) -> dict[str, Matrix]:
        if (
            self.dense is None
            or self.reduced is None
            or self.neighborhood_scale is None
            or self.reference_vectors is None
        ):
            raise ValueError("Missing dense feature transform.")
        distances = neighborhood(vectors, groups, self.reference_vectors, self.reference_groups)
        return {
            "dense": self.dense.apply(vectors),
            "dense_pca": self.reduced.apply(vectors),
            "neighborhood": self.neighborhood_scale.apply(distances, groups),
        }


def design(name: str, blocks: dict[str, Matrix], max_nnz: int) -> Matrix:
    if name.startswith("word"):
        return blocks["word"] * np.sqrt(12)
    if name == "char":
        return blocks["char"] * np.sqrt(12)
    if name in ("lex_struct", "hybrid"):
        columns = [
            blocks["word"] * np.sqrt(6),
            blocks["char"] * np.sqrt(6),
            sparse.csr_matrix(blocks["structural"]),
        ]
        if name == "hybrid":
            columns.append(sparse.csr_matrix(blocks["dense"]))
        if sum(column.nnz for column in columns) > max_nnz:
            raise ValueError("Combined representation exceeds the sparse bound.")
        return sparse.hstack(columns, format="csr")
    if name == "dense_neighborhood":
        return np.column_stack((blocks["dense"], blocks["neighborhood"]))
    return blocks[name]


def prepare_raw(
    prompts: list[RoutingPrompt],
    groups: np.ndarray,
    plan: RepresentationPlan,
    dense: np.ndarray | None = None,
) -> Raw:
    base = []
    extended = []
    word = []
    char = []
    for prompt in prompts:
        check_prompt(prompt, plan.max_prompt_chars)
        values = engineered(prompt)
        terms = lexical(prompt, plan.max_lexical_chars, ("word", "char"))
        base.append(values)
        extended.append(structure(prompt, values))
        word.append(terms["word"])
        char.append(terms["char"])
    return Raw(np.asarray(base), np.asarray(extended), word, char, dense, groups)
