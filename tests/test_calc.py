"""算术精度、输入白名单和求值前资源边界。"""

import json

import pytest

from backend.tools.calc import safe_calc


@pytest.mark.parametrize(
    "expression, expected",
    [
        (" (150 - 120) / 120 * 100 ", 25.0),
        ("((121 / 100) ** (1 / 2) - 1) * 100", 10.0),
        ("1.2e3 + 5E-1", 1200.5),
        ("-2 ** 2 + (+5)", 1),
        ("2 ** 3 ** 2", 512),
        ("2 ** -3", 0.125),
        ("-7 // 3", -3),
        ("-7 % 3", 2),
        ("2 ** 52", 4503599627370496),
        ("9007199254740991", 9007199254740991),
    ],
)
def test_safe_calc(expression, expected):
    result = safe_calc(expression)
    assert result == pytest.approx(expected)
    assert json.loads(json.dumps(result, allow_nan=False)) == result


@pytest.mark.parametrize(
    "expression",
    [
        None,
        42,
        "",
        " ",
        "1 +",
        "e",
        "1 # comment",
        "1\n+2",
        "0xff",
        "True + 1",
        "1j",
        "2(3)",
        "().__class__",
        "abs(-1)",
        "__import__('os').getcwd()",
        "open('secret')",
        "[1][0]",
        "(a := 1)",
        "lambda: 1",
        "1 << 100",
        "1 / 0",
        "1 // 0",
        "1 % 0",
        "0 ** -1",
        "(-1) ** .5",
        "1e9999",
        "1e-300 ** -2",
        "1e15 * 1e15",
        "2 ** 53",
        "(2 ** 52) ** 2",
        "9 ** 9 ** 9",
        "9 ** 1e10",
        "1" * 181,
        "+" * 32 + "1",
        "+".join(["(1+1+1+1)"] * 8),
    ],
)
def test_invalid_expressions_are_sanitized(expression):
    with pytest.raises(ValueError, match="^算式无效或超出安全计算范围$") as error:
        safe_calc(expression)
    assert error.value.__context__ is None


def test_power_limit_precedes_operation(monkeypatch):
    def unexpected(*_):
        pytest.fail("越界幂不得进入实际运算")

    monkeypatch.setattr("backend.tools.calc.operator.pow", unexpected)
    for expression in ("2**9007199254740991", "100000**100", "2.5**-5000"):
        with pytest.raises(ValueError):
            safe_calc(expression)
