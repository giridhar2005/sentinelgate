import pytest

from research.semantic_cache.length_reference import is_valid_length_response


def test_exact_length_reference_uses_rationals_and_requested_unit():
    assert is_valid_length_response("1", "in", "mm", '{"value":"25.4","unit":"mm"}')
    assert is_valid_length_response("-1", "ft", "cm", '{"value":"-30.4800","unit":"cm"}')
    assert not is_valid_length_response("1", "in", "mm", '{"value":"2.54","unit":"cm"}')
    assert not is_valid_length_response(
        "1", "in", "mm", '{"value":"25.39999999999999999999","unit":"mm"}'
    )


@pytest.mark.parametrize(
    "reply",
    [
        '{"value":"1000","unit":"mm","unit":"m"}',
        '{"value":1000,"unit":"mm"}',
        '{"value":"1e3","unit":"mm"}',
        '{"value":"１０００","unit":"mm"}',
        '{"value":"1000","unit":"mm","explanation":"converted"}',
        '{"value":"1000","unit":"mm"}' + " " * 257,
        '["1000", "mm"]',
    ],
)
def test_reference_denies_responses_outside_the_exact_output_contract(reply):
    assert not is_valid_length_response("1", "m", "mm", reply)


def test_unsupported_request_is_not_a_negative_response_label():
    with pytest.raises(ValueError, match="Unsupported length conversion request"):
        is_valid_length_response("1", "kg", "mm", '{"value":"1000","unit":"mm"}')


@pytest.mark.parametrize("quantity,source,target", [("1", "m", "ft"), ("9" * 50, "km", "m")])
def test_unrepresentable_exact_result_is_outside_the_stratum(quantity, source, target):
    with pytest.raises(ValueError, match="cannot be expressed within the decimal contract"):
        is_valid_length_response(quantity, source, target, "{}")
