"""Client for the standalone Candidate-Path rule extraction service (port 5100)."""

import os

import requests

DEFAULT_URL = os.environ.get("RULE_EXTRACTION_URL", "http://127.0.0.1:5100")


def _base_url() -> str:
    if os.environ.get("RULE_EXTRACTION_URL"):
        return os.environ["RULE_EXTRACTION_URL"].rstrip("/")
    from app.services.algorithm_runtime import load_algorithm_runtime_config
    runtime = load_algorithm_runtime_config()
    configured = runtime.hazard_reasoning.get("runtime_config", {}).get("paths", {}).get("rule_extraction_service")
    return str(configured or DEFAULT_URL).rstrip("/")


class RuleExtractionError(RuntimeError):
    pass


def predict(text: str, explain: bool = False, request_id: str | None = None) -> dict:
    try:
        resp = requests.post(
            f"{_base_url()}/v1/rule-extraction/predict",
            json={"text": text, "explain": explain, "request_id": request_id},
            timeout=120,
        )
        resp.raise_for_status()
    except requests.RequestException as exc:
        raise RuleExtractionError(f"要素抽取服务不可用: {exc}") from exc
    payload = resp.json()
    if payload.get("code") != 200:
        raise RuleExtractionError(payload.get("msg", "抽取失败"))
    return payload["data"]


def health() -> dict:
    try:
        resp = requests.get(f"{_base_url()}/health", timeout=5)
        return resp.json()
    except requests.RequestException:
        return {"status": "unreachable"}


def model_info() -> dict:
    try:
        resp = requests.get(f"{_base_url()}/v1/model-info", timeout=5)
        return resp.json()
    except requests.RequestException:
        return {}
