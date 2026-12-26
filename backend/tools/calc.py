"""受限数值计算器。Python 只负责解析语法，节点由这里逐个解释。"""

import ast
import math
import operator
import re

_MAX_LENGTH = 180
_MAX_DEPTH = 20
_MAX_NODES = 80
_MAX_VALUE = (1 << 53) - 1  # SSE 传给浏览器后，整数仍能由 JS Number 精确表示。
_MAX_EXPONENT = 1024
_BINARY = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}


def _checked(value: object) -> int | float:
    # bool 是 int 的子类。只接受这两种确切类型，也禁止复数和非有限浮点数。
    if type(value) not in (int, float) or abs(value) > _MAX_VALUE or not math.isfinite(value):
        raise ValueError
    return value


def _power(base: int | float, exponent: int | float) -> int | float:
    """先检查幂的规模。若先算再判断，恶意右结合幂塔可能早已耗尽内存。"""
    if abs(exponent) > _MAX_EXPONENT:
        raise ValueError
    if type(base) is int and type(exponent) is int and abs(base) >= 2:
        # a 的绝对值至少为 2**(bit_length-1)，幂的位数下界即可排除巨量计算。
        if (base.bit_length() - 1) * exponent >= 53:
            raise ValueError
    if base < 0 and isinstance(exponent, float) and not exponent.is_integer():
        raise ValueError
    return _checked(operator.pow(base, exponent))


def _visit(node: ast.AST, depth: int = 1) -> int | float:
    if depth > _MAX_DEPTH:
        raise ValueError
    if isinstance(node, ast.Constant):
        return _checked(node.value)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        value = _visit(node.operand, depth + 1)
        return value if isinstance(node.op, ast.UAdd) else -value
    if isinstance(node, ast.BinOp):
        operation = _BINARY.get(type(node.op))
        if operation is None and not isinstance(node.op, ast.Pow):
            raise ValueError
        left = _visit(node.left, depth + 1)
        right = _visit(node.right, depth + 1)
        return _power(left, right) if operation is None else _checked(operation(left, right))
    raise ValueError


def safe_calc(expression: str) -> int | float:
    """计算十进制算式，支持科学计数法。所有输入错误均以固定错误消息返回。"""
    error = "算式无效或超出安全计算范围"
    if type(expression) is not str or not 0 < len(expression) <= _MAX_LENGTH:
        raise ValueError(error)
    # 先限制解析器输入，拒绝进制前缀、注释、换行等。合法字符仍须通过 AST 白名单。
    if not re.fullmatch(r"[0-9eE.()+*/% \t-]+", expression):
        raise ValueError(error)
    try:
        tree = ast.parse(expression.strip(), mode="eval")
        if sum(1 for _ in ast.walk(tree)) <= _MAX_NODES:
            return _visit(tree.body)
    except (SyntaxError, ArithmeticError, ValueError, RecursionError):
        pass
    # 不把解析器中含有原始输入的异常或异常链带进调用方日志。
    raise ValueError(error)
