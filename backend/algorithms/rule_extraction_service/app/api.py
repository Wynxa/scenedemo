"""Minimal HTTP API for the Candidate-Path rule extraction service.

Endpoints:
  GET  /health                 liveness + model load state
  GET  /v1/model-info          manifest (versions, limits, sha256)
  POST /v1/rule-extraction/predict   {text} -> entities with char offsets
"""

import hashlib
import threading

from flask import Flask, jsonify, request

from app import config

app = Flask(__name__)

_load_state = {"loaded": False, "error": None}
_load_lock = threading.Lock()


def _ensure_loaded():
    if _load_state["loaded"]:
        return True
    with _load_lock:
        if _load_state["loaded"]:
            return True
        try:
            from app.model_loader import ModelRuntime
            ModelRuntime.instance()
            _load_state["loaded"] = True
            _load_state["error"] = None
        except Exception as exc:  # surface load errors via /health
            _load_state["error"] = str(exc)
            raise
    return True


@app.get("/health")
def health():
    return jsonify({
        "status": "ok" if _load_state["loaded"] else ("error" if _load_state["error"] else "loading"),
        "model_loaded": _load_state["loaded"],
        "error": _load_state["error"],
        "device": config.DEVICE,
    })


@app.get("/v1/model-info")
def model_info():
    return jsonify(config.MANIFEST)


@app.post("/v1/rule-extraction/predict")
def predict():
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    if not text:
        return jsonify({"code": 400, "msg": "text is required"}), 400
    try:
        _ensure_loaded()
    except Exception:
        return jsonify({"code": 503, "msg": "model not available", "error": _load_state["error"]}), 503

    from app.predictor import predict_text
    result = predict_text(text, trace=bool(data.get("explain")))
    result["request_id"] = data.get("request_id")
    return jsonify({"code": 200, "data": result})


if __name__ == "__main__":
    # Preload in background so the port opens fast.
    threading.Thread(target=_ensure_loaded, daemon=True).start()
    app.run(host=config.HOST, port=config.PORT, debug=False, use_reloader=False)
