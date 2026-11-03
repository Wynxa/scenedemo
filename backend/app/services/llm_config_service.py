"""LLM provider configuration service.

Security model:
- API keys are encrypted at rest with Fernet (derived from SECRET_KEY).
- Plaintext keys exist only in memory at call time.
- Read APIs return a masked key + md5 fingerprint, never plaintext.
"""

import base64
import hashlib
import os

from app.extensions import db
from app.models.llm import LLMProvider

_FERNET = None


def _fernet():
    global _FERNET
    if _FERNET is None:
        from flask import current_app
        from cryptography.fernet import Fernet

        secret = current_app.config.get("SECRET_KEY") or "dev-secret"
        derived = hashlib.sha256(secret.encode()).digest()
        _FERNET = Fernet(base64.urlsafe_b64encode(derived))
    return _FERNET


def encrypt_key(plaintext: str) -> tuple[str, str]:
    """Return (ciphertext, md5_fingerprint)."""
    token = _fernet().encrypt(plaintext.encode()).decode()
    fingerprint = hashlib.md5(plaintext.encode()).hexdigest()
    return token, fingerprint


def decrypt_key(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()


def get_active_provider() -> LLMProvider | None:
    return (
        LLMProvider.query.filter_by(is_active=True, status="active").first()
        or LLMProvider.query.filter_by(status="active").order_by(LLMProvider.id.desc()).first()
    )


def get_runtime_config() -> dict | None:
    """Runtime config for qwen_adapter: dict with base_url/model/api_key."""
    provider = get_active_provider()
    if provider is None or not provider.api_key_encrypted:
        return None
    return {
        "base_url": provider.base_url,
        "model": provider.model,
        "api_key": decrypt_key(provider.api_key_encrypted),
        "provider_name": provider.name,
    }


def set_config(*, name: str, base_url: str, model: str, api_key: str | None, is_active: bool = True) -> LLMProvider:
    provider = get_active_provider() or LLMProvider()
    provider.name = name
    provider.base_url = base_url
    provider.model = model
    provider.is_active = is_active
    provider.status = "active"
    if api_key:  # only rotate when a new key is provided
        ciphertext, fingerprint = encrypt_key(api_key)
        provider.api_key_encrypted = ciphertext
        provider.api_key_fingerprint = fingerprint
    db.session.add(provider)
    db.session.commit()
    return provider


def test_connectivity(provider: LLMProvider) -> dict:
    """Call the provider with one tiny completion; never leaks the key."""
    import requests

    try:
        api_key = decrypt_key(provider.api_key_encrypted)
    except Exception as exc:
        return {"ok": False, "error": f"密钥解密失败: {exc}"}

    try:
        resp = requests.post(
            provider.base_url,
            headers={"Authorization": f"Bearer {api_key}"},
            json={
                "model": provider.model,
                "messages": [{"role": "user", "content": "ping"}],
                "max_tokens": 8,
            },
            timeout=30,
        )
        if resp.status_code == 200:
            return {"ok": True, "model": provider.model}
        detail = resp.json().get("error", {}).get("message", resp.text[:120]) if resp.text else resp.status_code
        return {"ok": False, "error": f"HTTP {resp.status_code}: {detail}"}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}
