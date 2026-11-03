from datetime import datetime

from app.extensions import db


class LLMProvider(db.Model):
    """Configured LLM provider for rule extraction (Qwen-compatible API).

    The API key is stored encrypted (Fernet, key derived from SECRET_KEY).
    Plaintext never leaves the backend: read APIs return a masked key and an
    md5 fingerprint only.
    """
    __tablename__ = "llm_provider"

    id = db.Column(db.Integer, primary_key=True, autoincrement=True)
    name = db.Column(db.String(64), nullable=False)
    base_url = db.Column(db.String(256), nullable=False)
    model = db.Column(db.String(128), nullable=False)
    api_key_encrypted = db.Column(db.Text)          # reversible ciphertext
    api_key_fingerprint = db.Column(db.String(32))  # md5, display/verify only
    is_active = db.Column(db.Boolean, default=False)
    status = db.Column(db.String(16), default="active")
    creator_id = db.Column(db.Integer, default=0)
    create_time = db.Column(db.DateTime, default=datetime.now)
    update_time = db.Column(db.DateTime, default=datetime.now, onupdate=datetime.now)

    def to_dict(self, mask_key=True):
        return {
            "id": self.id,
            "name": self.name,
            "baseUrl": self.base_url,
            "model": self.model,
            "hasKey": bool(self.api_key_encrypted),
            "keyMask": self._mask() if mask_key else None,
            "keyFingerprint": self.api_key_fingerprint,
            "isActive": bool(self.is_active),
            "status": self.status,
            "createTime": self.create_time.strftime("%Y-%m-%d %H:%M:%S") if self.create_time else None,
            "updateTime": self.update_time.strftime("%Y-%m-%d %H:%M:%S") if self.update_time else None,
        }

    def _mask(self):
        # Masked form is derived from fingerprint, never from plaintext.
        fp = self.api_key_fingerprint or ""
        return f"sk-****{fp[-4:]}" if fp else "未配置"
