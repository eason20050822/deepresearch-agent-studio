"""模型输入之外的公共输出边界。Trace、任务快照和 SSE 使用同一套字段与文本规则。"""

import math
import re
from collections.abc import Mapping
from typing import Any

_MASK = "[REDACTED]"
# 过滤凭据与内部推理字段，保留 prompt_tokens、token_budget 等计量字段。
_SECRET_FIELD = re.compile(
    r"(?:apikey|authorization|password|secret|accesstoken|refreshtoken|apitoken|"
    r"authtoken|authkey|privatekey|cookie|credentials)$|"
    r"^(?:auth|token|chainofthought|reasoningcontent|reasoning|traceback)$"
)
_INLINE_SECRET = re.compile(
    r"""(?i)\bbearer\s+[\w.~+/=-]+|authorization:\s*basic\s+\S+|(?<![a-z0-9])sk-[a-z0-9_-]{8,}"""
    r"""|(?<![a-z0-9])(?:api[_-]?key|access[_-]?token|token|password|secret)"""
    r"""["']?\s*[:=]\s*["']?[^\s&"',}]+|(?<=://)[^/\s:@]+:[^/\s@]+@"""
)


def redact_text(text: str) -> str:
    """对整段文本先处理再分片，否则跨 SSE 分片的凭据模式无法被识别。"""
    return _INLINE_SECRET.sub(_MASK, text)


def _private(name: str) -> bool:
    return bool(_SECRET_FIELD.search(re.sub("[^a-z0-9]", "", name.lower())))


def public_copy(value: Any, name: str = "", *, trace: bool = False, depth: int = 0) -> Any:
    """构造脱敏副本。Trace 容忍第三方对象，数据库正常写入仍严格校验 JSON。"""
    if _private(name):
        return _MASK
    if trace and depth > 16:
        return "[depth limit]"
    if isinstance(value, Mapping):
        clean = {
            str(k): public_copy(v, str(k), trace=trace, depth=depth + 1) for k, v in value.items()
        }
        if "value" in value and _private(str(value.get("key", ""))):
            clean["value"] = _MASK
        return clean
    if isinstance(value, (list, tuple)):
        return [public_copy(item, trace=trace, depth=depth + 1) for item in value]
    if isinstance(value, str):
        return redact_text(value)
    if trace and isinstance(value, float) and not math.isfinite(value):
        return None
    if trace and value is not None and not isinstance(value, (bool, int, float)):
        # 未知对象的 repr 可能携带请求头、连接地址或完整异常。
        return "[unsupported]"
    return value
