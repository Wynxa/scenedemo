"""SiliconFlow-compatible LLM adapter for clause extraction / pre-annotation.

The key is read from the QWEN_API_KEY env var (user fills it later). All
calls go through the OpenAI-compatible chat completions API.
"""

import base64
import json
import os

import requests

DEFAULT_BASE_URL = "https://api.siliconflow.cn/v1/chat/completions"
DEFAULT_MODEL = "deepseek-ai/DeepSeek-V4-Flash"

EXTRACTION_SYSTEM_PROMPT = (
    "你是施工安全规范文本分析助手。给定一段规范条款文本，"
    "提取其中的条款结构信息并以 JSON 返回："
    '{"clause_path": "条款编号，如 6.1.2，无法判断则为空", '
    '"polarity": "positive|negative", '
    '"ppe_objects": ["安全帽", ...], '
    '"actions": [...], "objects": [...], "subjects": [...], '
    '"scene_keywords": [...], '
    '"summary": "一句话概括该条款要求"}。'
    "只输出 JSON，不要输出其他内容。"
)

PREANNOTATE_SYSTEM_PROMPT = (
    "你是施工安全规范的实体标注助手。对给定条款文本，按以下七类实体给出字符级标注："
    "SCENE(场景), SUBJECT(主体), CONSTRAINT(情态约束如 必须/不得/严禁), "
    "ACTION(动作), OBJECT(对象), TARGET(目标), TEMP_EXCEPTION(时间或例外条件)。"
    "输出 JSON 数组：[{\"start\":起,\"end\":止,\"text\":\"原文切片\",\"type\":\"类型\"}]，"
    "偏移为左闭右闭、从 0 开始。只输出 JSON 数组。"
)


def _config():
    """Prefer DB-configured provider; fall back to env vars."""
    try:
        from app.services.llm_config_service import get_runtime_config
        runtime = get_runtime_config()
        if runtime and runtime.get("api_key"):
            return {
                "api_key": runtime["api_key"],
                "base_url": runtime["base_url"],
                "model": runtime["model"],
            }
    except Exception:
        pass  # table missing / DB issue -> fall back to env
    return {
        "api_key": os.environ.get("QWEN_API_KEY", ""),
        "base_url": os.environ.get("QWEN_BASE_URL", DEFAULT_BASE_URL),
        "model": os.environ.get("QWEN_MODEL", DEFAULT_MODEL),
    }


def current_source() -> str:
    """Where the active config comes from: 'database' or 'env' (no secrets)."""
    try:
        from app.services.llm_config_service import get_runtime_config
        runtime = get_runtime_config()
        if runtime and runtime.get("api_key"):
            return "database"
    except Exception:
        pass
    return "env" if os.environ.get("QWEN_API_KEY") else "none"


def is_configured() -> bool:
    return bool(_config()["api_key"])


OCR_SYSTEM_PROMPT = (
    "你是施工规范文档 OCR 助手。图片是一页规范文档，请完整转录页面中的文字，"
    "保持条款编号（如 6.1.2）和原有分行，不要添加任何解释或总结。"
    "直接输出转录文本，不要输出 JSON 或代码块。"
)

VISION_MODEL_FALLBACK = "Qwen/Qwen2.5-VL-32B-Instruct"


def _chat(system: str, user: str, timeout: int = 60) -> str:
    cfg = _config()
    if not cfg["api_key"]:
        raise RuntimeError("QWEN_API_KEY 未配置")
    resp = requests.post(
        cfg["base_url"],
        headers={"Authorization": f"Bearer {cfg['api_key']}"},
        json={
            "model": cfg["model"],
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0.1,
        },
        timeout=timeout,
    )
    resp.raise_for_status()
    payload = resp.json()
    return payload["choices"][0]["message"]["content"]


def _chat_vision(system: str, image_jpeg: bytes, user: str = "", timeout: int = 180) -> str:
    """Multimodal call: page image + prompt. Uses a VL model; when the DB
    provider config explicitly names a VL model it is used, otherwise a
    Qwen-VL fallback name is tried first and the text model as last resort."""
    cfg = _config()
    if not cfg["api_key"]:
        raise RuntimeError("QWEN_API_KEY 未配置")

    base = cfg["base_url"].rsplit("/", 1)[0]  # .../v1
    vision_model = os.environ.get("QWEN_VISION_MODEL", "")
    if not vision_model:
        configured = cfg["model"].lower()
        vision_model = cfg["model"] if any(k in configured for k in ("vl", "vision", "4o", "omni")) else VISION_MODEL_FALLBACK

    content = [
        {"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(image_jpeg).decode()}},
    ]
    if user:
        content.append({"type": "text", "text": user})
    elif system:
        content.append({"type": "text", "text": "请转录本页文字"})

    errors = []
    for model in dict.fromkeys([vision_model, cfg["model"]]):  # dedupe, keep order
        try:
            resp = requests.post(
                cfg["base_url"],
                headers={"Authorization": f"Bearer {cfg['api_key']}"},
                json={
                    "model": model,
                    "messages": [
                        {"role": "system", "content": system},
                        {"role": "user", "content": content},
                    ],
                    "temperature": 0.1,
                },
                timeout=timeout,
            )
            if resp.status_code == 200:
                return resp.json()["choices"][0]["message"]["content"]
            errors.append(f"{model}: HTTP {resp.status_code} {resp.text[:150]}")
        except requests.RequestException as exc:
            errors.append(f"{model}: {exc}")
    raise RuntimeError("视觉模型调用失败 -> " + " | ".join(errors))


def ocr_page(image_jpeg: bytes) -> dict:
    """OCR one rendered page image; returns transcribed text."""
    raw = _chat_vision(OCR_SYSTEM_PROMPT, image_jpeg)
    return {"raw_response": raw, "text": raw.strip(), "model": _config()["model"]}


def _parse_json(text: str):
    """Extract JSON from a model reply that may wrap it in code fences."""
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```")[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    start = min([i for i in (cleaned.find("{"), cleaned.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("模型回复中未找到 JSON")
    return json.loads(cleaned[start:])


def extract_clause(text: str) -> dict:
    raw = _chat(EXTRACTION_SYSTEM_PROMPT, text)
    data = _parse_json(raw)
    return {"raw_response": raw, "structured": data, "model": _config()["model"]}


def preannotate(text: str) -> dict:
    raw = _chat(PREANNOTATE_SYSTEM_PROMPT, text)
    spans = _parse_json(raw)
    # Validate offsets against the source text; drop invalid spans.
    valid = []
    for span in spans if isinstance(spans, list) else []:
        s, e = int(span.get("start", -1)), int(span.get("end", -1))
        if 0 <= s <= e < len(text) and text[s:e + 1] == span.get("text", text[s:e + 1]):
            span["type"] = str(span.get("type", "")).upper()
            if span["type"] in {"SCENE", "SUBJECT", "CONSTRAINT", "ACTION", "OBJECT", "TARGET", "TEMP_EXCEPTION"}:
                valid.append(span)
    return {
        "raw_response": raw,
        "spans": valid,
        "rejected": len(spans) - len(valid) if isinstance(spans, list) else 0,
        "model": _config()["model"],
    }
