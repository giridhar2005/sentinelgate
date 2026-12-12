"""Offline response adjudication for the proposed exact length conversion stratum."""

from __future__ import annotations

import json
import re
from fractions import Fraction

_DECIMAL = re.compile(r"[+-]?[0-9]{1,50}(?:\.[0-9]{1,20})?")
_METRES = {
    "km": Fraction(1000),
    "m": Fraction(1),
    "cm": Fraction(1, 100),
    "mm": Fraction(1, 1000),
    "in": Fraction(127, 5000),
    "ft": Fraction(381, 1250),
}


def _unique_object(items: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate response field.")
    return result


def is_valid_length_response(
    quantity: str, source_unit: str, target_unit: str, response: str
) -> bool:
    """Check delivered response bytes against a frozen typed request and output contract.

    Unsupported request parameters are intake errors, outside the label denominator.
    The caller owns eligibility, source rights and binding these values to the request.
    """
    if (
        _DECIMAL.fullmatch(quantity) is None
        or source_unit not in _METRES
        or target_unit not in _METRES
    ):
        raise ValueError("Unsupported length conversion request.")
    expected = Fraction(quantity) * _METRES[source_unit] / _METRES[target_unit]
    if abs(expected) >= 10**50 or (expected * 10**20).denominator != 1:
        raise ValueError("Length conversion cannot be expressed within the decimal contract.")
    if len(response) > 256:
        return False
    try:
        answer = json.loads(response, object_pairs_hook=_unique_object)
    except ValueError:
        return False
    if not isinstance(answer, dict) or answer.keys() != {"value", "unit"}:
        return False
    value = answer["value"]
    return (
        answer["unit"] == target_unit
        and isinstance(value, str)
        and _DECIMAL.fullmatch(value) is not None
        and Fraction(value) == expected
    )
