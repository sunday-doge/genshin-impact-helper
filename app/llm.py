"""DeepSeek（OpenAI 兼容）接口封装与本地设置。"""
from __future__ import annotations

import contextvars
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from . import config

SETTINGS_PATH: Path = config.DATA_DIR / "settings.json"

DEFAULTS = {
    "api_key": "",
    "base_url": "https://api.deepseek.com",
    "model": "deepseek-flash",
    "thinking": "0",
    "reasoning_effort": "none",
    "max_tokens": "2000",
    "thinking_max_tokens": "16000",
    "lore_model": "",
    "lore_thinking": "0",
    "lore_verify": "1",
}

MAX_TOKENS_LIMIT = 393216  # 官方文档：max_tokens 取值 1 ~ 384K
REASONING_EFFORTS = ("none", "low", "high", "max")


def _int_setting(value, default: int) -> int:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def _truthy(value) -> bool:
    return str(value).strip().lower() in ("1", "true", "on", "yes")


def load_settings() -> dict:
    data = dict(DEFAULTS)
    if SETTINGS_PATH.is_file():
        try:
            stored = json.loads(SETTINGS_PATH.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass
    return data


def save_settings(patch: dict) -> dict:
    data = load_settings()
    for key in DEFAULTS:
        if key in patch and patch[key] is not None:
            value = patch[key]
            if key == "thinking":
                value = "1" if _truthy(value) else "0"
            elif key == "reasoning_effort":
                value = str(value).strip().lower()
                if value not in REASONING_EFFORTS:
                    value = "none"
            elif key in ("max_tokens", "thinking_max_tokens"):
                value = str(max(1, min(int(value), MAX_TOKENS_LIMIT)))
            data[key] = str(value).strip()
    SETTINGS_PATH.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return public_settings()


def public_settings() -> dict:
    data = load_settings()
    key = data["api_key"]
    masked = f"{key[:6]}…{key[-4:]}" if len(key) > 12 else ("已配置" if key else "")
    return {
        "configured": bool(key),
        "key_masked": masked,
        "base_url": data["base_url"],
        "model": data["model"],
        "thinking": _truthy(data.get("thinking")),
        "reasoning_effort": data.get("reasoning_effort") or "none",
        "max_tokens": _int_setting(data.get("max_tokens"), 2000),
        "thinking_max_tokens": _int_setting(data.get("thinking_max_tokens"), 16000),
        "lore_model": data.get("lore_model") or "",
        "lore_thinking": _truthy(data.get("lore_thinking")),
        "lore_verify": _truthy(data.get("lore_verify", "1")),
    }


_USAGE: contextvars.ContextVar[dict | None] = contextvars.ContextVar("deepseek_usage", default=None)

# 官方价（美元/百万 token），取自 api-docs.deepseek.com/quick_start/pricing
PRICES = {
    "flash": {
        "peak": {"input": 0.30, "cache": 0.006, "output": 1.20},
        "off": {"input": 0.15, "cache": 0.003, "output": 0.60},
    },
    "v4-pro": {
        "peak": {"input": 1.32, "cache": 0.044, "output": 3.96},
        "off": {"input": 0.66, "cache": 0.022, "output": 1.98},
    },
}
USD_TO_CNY = 7.1


def _peak_now() -> bool:
    """高峰：UTC 01:00-04:00、06:00-10:00，周一至周五（未排除中国节假日）。"""
    now = datetime.now(timezone.utc)
    return now.weekday() < 5 and (1 <= now.hour < 4 or 6 <= now.hour < 10)


def _model_key(model: str) -> str:
    return "v4-pro" if "pro" in (model or "").lower() else "flash"


def start_usage() -> contextvars.Token:
    meter = {
        "calls": 0,
        "prompt": 0,
        "completion": 0,
        "cache_hit": 0,
        "cache_miss": 0,
        "by_model": {},
    }
    return _USAGE.set(meter)


def stop_usage(token: contextvars.Token) -> None:
    try:
        _USAGE.reset(token)
    except ValueError:
        _USAGE.set(None)


def record_usage(model: str, usage: dict | None) -> None:
    if not usage:
        return
    meter = _USAGE.get()
    if meter is None:
        return
    prompt = int(usage.get("prompt_tokens") or 0)
    completion = int(usage.get("completion_tokens") or 0)
    hit = int(usage.get("prompt_cache_hit_tokens") or 0)
    miss = usage.get("prompt_cache_miss_tokens")
    miss = int(miss) if miss is not None else max(0, prompt - hit)
    key = _model_key(model)
    bucket = meter["by_model"].setdefault(
        key, {"calls": 0, "prompt": 0, "completion": 0, "cache_hit": 0, "cache_miss": 0}
    )
    for target in (meter, bucket):
        target["calls"] += 1
        target["prompt"] += prompt
        target["completion"] += completion
        target["cache_hit"] += hit
        target["cache_miss"] += miss


def usage_summary(meter: dict | None = None) -> dict:
    meter = meter or _USAGE.get()
    if not meter:
        return {"calls": 0, "prompt": 0, "completion": 0, "cache_hit": 0, "cache_miss": 0, "cost_usd": 0.0, "cost_cny": 0.0, "peak": _peak_now(), "by_model": {}}
    peak = _peak_now()
    bucket_key = "peak" if peak else "off"
    cost = 0.0
    by_model = {}
    for key, item in meter["by_model"].items():
        price = PRICES.get(key, PRICES["flash"])[bucket_key]
        model_cost = (
            item["cache_miss"] * price["input"] / 1_000_000
            + item["cache_hit"] * price["cache"] / 1_000_000
            + item["completion"] * price["output"] / 1_000_000
        )
        cost += model_cost
        by_model[key] = {**item, "cost_usd": round(model_cost, 6)}
    summary = {
        "calls": meter["calls"],
        "prompt": meter["prompt"],
        "completion": meter["completion"],
        "cache_hit": meter["cache_hit"],
        "cache_miss": meter["cache_miss"],
        "cost_usd": round(cost, 6),
        "cost_cny": round(cost * USD_TO_CNY, 4),
        "peak": peak,
        "by_model": by_model,
    }
    return summary


def _post(url: str, key: str, payload: dict, timeout: int) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {key}"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        record_usage(str(payload.get("model") or ""), data.get("usage"))
        return data
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "ignore")[:300]
        raise RuntimeError(f"DeepSeek 返回 {exc.code}：{detail}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"无法连接 DeepSeek：{exc.reason}") from exc


def _content(data: dict) -> str:
    try:
        return data["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"DeepSeek 返回格式异常：{str(data)[:200]}") from exc


def chat_tools(
    messages: list[dict],
    tools: list[dict],
    temperature: float = 0.3,
    max_tokens: int = 1500,
    timeout: int = 180,
    tool_choice: str = "auto",
    model: str | None = None,
) -> dict:
    """带工具的 chat：返回完整 message（可能含 tool_calls）。"""
    settings = load_settings()
    key = settings["api_key"]
    if not key:
        raise RuntimeError("尚未配置 DeepSeek API Key，请到「数据」页填写")
    url = settings["base_url"].rstrip("/") + "/chat/completions"
    payload = {
        "model": model or settings["model"] or "deepseek-flash",
        "messages": messages,
        "tools": tools,
        "tool_choice": tool_choice,
        "temperature": temperature,
        "max_tokens": max_tokens,
        "stream": False,
        "thinking": {"type": "disabled"},
    }
    data = _post(url, key, payload, timeout)
    try:
        return data["choices"][0]["message"]
    except (KeyError, IndexError, TypeError) as exc:
        raise RuntimeError(f"DeepSeek 返回格式异常：{str(data)[:200]}") from exc


def chat_stream(
    messages: list[dict],
    *,
    temperature: float = 0.3,
    max_tokens: int | None = None,
    timeout: int = 300,
    model: str | None = None,
    effort: str | None = None,
):
    """流式 chat：逐段 yield content（SSE），用于前端打字机输出。"""
    settings = load_settings()
    key = settings["api_key"]
    if not key:
        raise RuntimeError("尚未配置 DeepSeek API Key，请到「数据」页填写")
    url = settings["base_url"].rstrip("/") + "/chat/completions"
    effort_value = (effort or settings.get("reasoning_effort") or "").strip().lower()
    use_effort = effort_value in REASONING_EFFORTS
    use_thinking = (effort_value != "none") if use_effort else _truthy(settings.get("thinking"))
    base_tokens = max_tokens if max_tokens is not None else _int_setting(settings.get("max_tokens"), 2000)
    tokens = base_tokens
    body = {
        "model": model or settings["model"] or "deepseek-flash",
        "messages": messages,
        "temperature": temperature,
        "max_tokens": max(1, min(int(tokens), MAX_TOKENS_LIMIT)),
        "stream": True,
        "stream_options": {"include_usage": True},
    }
    if use_effort:
        body["reasoning_effort"] = effort_value
    else:
        body["thinking"] = {"type": "enabled" if use_thinking else "disabled"}
    request = urllib.request.Request(
        url,
        data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json", "Authorization": "Bearer " + key},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=timeout) as response:
        for raw in response:
            line = raw.decode("utf-8", "ignore").strip()
            if not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            try:
                chunk = json.loads(payload)
            except ValueError:
                continue
            if chunk.get("usage"):
                record_usage(str(body.get("model") or ""), chunk.get("usage"))
            choices = chunk.get("choices") or []
            if not choices:
                continue
            delta = choices[0].get("delta") or {}
            content = delta.get("content")
            if content:
                yield content


def chat(
    messages: list[dict],
    json_mode: bool = False,
    temperature: float = 0.3,
    max_tokens: int | None = None,
    timeout: int = 300,
    thinking: bool | None = None,
    model: str | None = None,
    effort: str | None = None,
) -> str:
    settings = load_settings()
    key = settings["api_key"]
    if not key:
        raise RuntimeError("尚未配置 DeepSeek API Key，请到「数据」页填写")
    url = settings["base_url"].rstrip("/") + "/chat/completions"
    effort = (effort or settings.get("reasoning_effort") or "").strip().lower()
    use_effort = effort in REASONING_EFFORTS
    use_thinking = (effort != "none") if use_effort else _truthy(settings.get("thinking"))
    if thinking is not None:
        use_thinking = bool(thinking)
    base_tokens = max_tokens if max_tokens is not None else _int_setting(settings.get("max_tokens"), 2000)
    think_tokens = _int_setting(settings.get("thinking_max_tokens"), 16000)
    if use_thinking and effort == "max":
        think_tokens = max(think_tokens, 32000)
    tokens = max(base_tokens, think_tokens) if use_thinking else base_tokens
    tokens = max(1, min(int(tokens), MAX_TOKENS_LIMIT))

    def payload_for(enable_thinking: bool, max_out: int, force_off: bool = False) -> dict:
        body = {
            "model": model or settings["model"] or "deepseek-flash",
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_out,
            "stream": False,
        }
        if use_effort and not force_off:
            # provided reasoning_effort takes precedence over thinking object
            body["reasoning_effort"] = effort
        else:
            # deepseek-flash 默认开启思考，会把 max_tokens 全消耗在 reasoning 上导致 content 为空
            body["thinking"] = {"type": "enabled" if enable_thinking else "disabled"}
        if json_mode:
            body["response_format"] = {"type": "json_object"}
        return body

    content = _content(_post(url, key, payload_for(use_thinking, tokens), timeout))
    if use_thinking and not content.strip():
        # 思考把输出预算吃完了（或触发了 JSON 替换），自动关闭思考重试一次
        content = _content(_post(url, key, payload_for(False, base_tokens, force_off=True), timeout))
    if not content.strip():
        raise RuntimeError("模型返回了空内容")
    return content


def parse_json_reply(text: str) -> dict:
    """容错解析模型返回的 JSON（去掉 ```json 围栏等）。"""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start >= 0 and end > start:
        cleaned = cleaned[start : end + 1]
    return json.loads(cleaned)
