"""模型连接参数。密钥和地址配对读取，避免切换供应商时串用凭据。"""

import os
from pathlib import Path
from typing import Any, Literal

import httpx
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator

_ENV_PATH = Path(__file__).resolve().parents[2] / ".env"
_DEFAULT_BASE = "https://api.openai.com/v1"
_LOCAL = {"127.0.0.1", "localhost", "::1"}
_VARS = {
    "mode": "LLM_MODE",
    "model": "OPENAI_MODEL",
    "input_price_per_million": "LLM_INPUT_PRICE_PER_MILLION",
    "output_price_per_million": "LLM_OUTPUT_PRICE_PER_MILLION",
    "timeout_s": "LLM_TIMEOUT_S",
}


class LLMConfig(BaseModel):
    """配置在任务创建时冻结。金额单位为美元，单价默认为零，交由用户按模型填写。"""

    model_config = ConfigDict(
        extra="forbid", frozen=True, hide_input_in_errors=True, allow_inf_nan=False
    )
    mode: Literal["auto", "offline", "real"] = "auto"
    base_url: str = Field(default=_DEFAULT_BASE, max_length=2048)
    api_key: SecretStr = Field(default=SecretStr(""), exclude=True, repr=False)
    model: str = Field(default="gpt-4o-mini", min_length=1, max_length=256)
    input_price_per_million: float = Field(default=0, ge=0, le=1e12)
    output_price_per_million: float = Field(default=0, ge=0, le=1e12)
    timeout_s: float = Field(default=45, gt=0, le=600)

    @field_validator("api_key")
    @classmethod
    def validate_key(cls, secret: SecretStr) -> SecretStr:
        key = secret.get_secret_value().strip()
        if not key.isascii() or any(not 33 <= ord(c) <= 126 for c in key):
            raise ValueError("API Key 只能包含可见 ASCII 字符，不能含空格或换行")
        return SecretStr(key)

    @field_validator("base_url")
    @classmethod
    def validate_endpoint(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        try:
            url = httpx.URL(value)
        except (httpx.InvalidURL, ValueError):
            raise ValueError("模型接口地址无效") from None
        if not url.host or url.userinfo or any(char in value for char in "?#\\"):
            raise ValueError("模型接口地址不能包含认证信息、查询串或片段")
        if url.scheme != "https" and not (url.scheme == "http" and url.host in _LOCAL):
            raise ValueError("仅允许 HTTPS 模型接口或本机回环地址的 HTTP 接口")
        return value

    @model_validator(mode="after")
    def require_credentials(self) -> "LLMConfig":
        if self.mode == "real" and not self.api_key and httpx.URL(self.base_url).host not in _LOCAL:
            raise ValueError("远程模型需要 API Key，请配置后重试，或切换到离线模式")
        return self

    @property
    def resolved_mode(self) -> Literal["offline", "real"]:
        """无密钥默认离线。本地 Ollama 无需密钥时需显式选择 real。"""
        if self.mode == "auto":
            return "real" if self.api_key else "offline"
        return self.mode

    @classmethod
    def from_env(cls, **overrides: Any) -> "LLMConfig":
        """读取项目根目录 .env 和进程环境，再应用本次请求的非空字段。"""
        env_file = dotenv_values(_ENV_PATH, encoding="utf-8-sig", interpolate=False)
        values: dict[str, Any] = {}
        for field, name in _VARS.items():
            value = os.getenv(name) or env_file.get(name)
            if value:
                values[field] = value

        # 地址和密钥必须来自同一配置源。避免机器已有的网关地址收到 .env 里的密钥，
        # 也避免项目 .env 指定的任意地址接收宿主机上的 OpenAI 密钥。
        if os.getenv("OPENAI_API_KEY"):
            source = os.environ
        elif env_file.get("OPENAI_API_KEY") or env_file.get("OPENAI_BASE_URL"):
            source = env_file
        else:
            source = os.environ
        base = source.get("OPENAI_BASE_URL") or _DEFAULT_BASE
        values.update(base_url=base, api_key=source.get("OPENAI_API_KEY") or "")

        # 只有地址完全一致才可复用服务端密钥。比较路径而非仅域名，兼容多租户网关。
        supplied = {k: v for k, v in overrides.items() if v is not None and str(v).strip()}
        # 页面只填临时密钥时使用界面上标出的默认地址，绝不隐式发送到进程中的其他网关。
        if "api_key" in supplied and "base_url" not in supplied:
            supplied["base_url"] = _DEFAULT_BASE
        requested = str(supplied.get("base_url", base))
        if requested.strip().rstrip("/") != base.strip().rstrip("/"):
            values["api_key"] = ""
        values.update(supplied)
        return cls.model_validate(values)
