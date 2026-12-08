"""Atomic publish / snapshot / rollback for the active rule JSON."""

import hashlib
import json
import os
import shutil
from datetime import datetime
from pathlib import Path

RULES_ROOT = Path(os.environ["RULES_ROOT"]) if os.environ.get("RULES_ROOT") else (
    Path(__file__).resolve().parent.parent.parent
    / "resources" / "hazard_reasoning" / "rules"
)
ACTIVE_PATH = RULES_ROOT / "active" / "hazard_context_policies.json"
VERSIONS_DIR = RULES_ROOT / "versions"
DRAFTS_DIR = RULES_ROOT / "drafts"


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _cache_clear():
    """Clear the hazard reasoning context policy lru_cache if the service is
    running in the same process; otherwise the separate service reloads via
    its own restart. Works across module instances by path matching."""
    cleared = []
    # Simpler and reliable: the hazard service module caches by path; we
    # import it lazily and clear directly.
    try:
        import importlib
        import sys

        for name in ("app.modules.context_config", "context_config",
                     "services.hazard_reasoning_service.app.modules.context_config",
                     "hazard_reasoning_service.app.modules.context_config"):
            module = sys.modules.get(name)
            if module is None:
                continue
            fn = getattr(module, "load_context_config", None)
            if fn is not None and hasattr(fn, "cache_clear"):
                fn.cache_clear()
                cleared.append(name)
    except Exception:
        pass
    return cleared


def save_draft(payload: dict) -> str:
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    draft_path = DRAFTS_DIR / "draft_current.json"
    with open(draft_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)
    return str(draft_path)


def publish(payload: dict, note: str = "") -> dict:
    """Atomic replace + version snapshot. Returns publish metadata."""
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
    (RULES_ROOT / "active").mkdir(parents=True, exist_ok=True)

    # 1. write temp file
    tmp_path = ACTIVE_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, ensure_ascii=False, indent=2)

    # 2. re-read & verify valid JSON
    with open(tmp_path, encoding="utf-8") as fh:
        json.load(fh)

    # 3. snapshot current active version
    if ACTIVE_PATH.exists():
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(ACTIVE_PATH, VERSIONS_DIR / f"rules_{stamp}.json")

    # 4. atomic replace
    os.replace(tmp_path, ACTIVE_PATH)

    # 5. clear caches
    cleared = _cache_clear()

    return {
        "path": str(ACTIVE_PATH),
        "sha256": _sha256(ACTIVE_PATH),
        "published_at": datetime.now().isoformat(timespec="seconds"),
        "note": note,
        "cache_cleared": cleared,
    }


def list_versions() -> list[dict]:
    if not VERSIONS_DIR.exists():
        return []
    versions = []
    for path in sorted(VERSIONS_DIR.glob("*.json"), reverse=True):
        versions.append({
            "name": path.name,
            "size": path.stat().st_size,
            "sha256": _sha256(path),
            "modified": datetime.fromtimestamp(path.stat().st_mtime).isoformat(timespec="seconds"),
        })
    return versions


def rollback(name: str) -> dict:
    source = VERSIONS_DIR / name
    if not source.exists():
        raise FileNotFoundError(f"版本不存在: {name}")
    with open(source, encoding="utf-8") as fh:
        payload = json.load(fh)
    result = publish(payload, note=f"rollback to {name}")
    return result


def get_active() -> dict:
    with open(ACTIVE_PATH, encoding="utf-8") as fh:
        return json.load(fh)
