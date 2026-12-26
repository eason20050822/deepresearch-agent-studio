"""模型适配层的公开接口。Agent 只需提供结构化输入和等价的离线函数。"""

from .client import LLMClient, LLMError, Reply, estimate_tokens
from .config import LLMConfig

__all__ = ["LLMClient", "LLMConfig", "LLMError", "Reply", "estimate_tokens"]
