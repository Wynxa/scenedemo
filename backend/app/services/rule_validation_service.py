"""Validate a draft context policy against schema + semantic whitelists."""

import json
from pathlib import Path

SCHEMA_PATH = (
    Path(__file__).resolve().parent.parent.parent
    / "resources" / "hazard_reasoning" / "rules" / "schemas" / "hazard_context_policy.schema.json"
)
LEXICON_PATH = Path(__file__).resolve().parent.parent.parent / "resources" / "rule_engine" / "visual_predicates_v1.json"
CATALOG_PATH = Path(__file__).resolve().parent.parent.parent / "resources" / "rule_engine" / "context_catalog_v1.json"


def _load(path):
    with open(path, encoding="utf-8") as fh:
        return json.load(fh)


def validate_policy(payload: dict) -> dict:
    errors: list[str] = []
    warnings: list[str] = []

    # 1. JSON Schema (if jsonschema installed; fallback to manual checks).
    try:
        import jsonschema
        schema = _load(SCHEMA_PATH)
        jsonschema.validate(payload, schema)
    except ImportError:
        if "contexts" not in payload or not isinstance(payload["contexts"], list):
            errors.append("缺少 contexts 数组")
    except jsonschema.ValidationError as exc:
        errors.append(f"Schema 校验失败: {exc.message}")

    lexicon = _load(LEXICON_PATH)
    catalog = _load(CATALOG_PATH)
    known_contexts = {c["context_id"] for c in catalog["contexts"]}

    contexts = payload.get("contexts", [])
    ids = [c.get("context_id") for c in contexts]
    if len(ids) != len(set(ids)):
        errors.append("context_id 存在重复")
    if not any(c.get("match_mode") == "default" for c in contexts):
        warnings.append("缺少 match_mode=default 的兜底规则")

    for c in contexts:
        cid = c.get("context_id", "?")
        if cid not in known_contexts:
            errors.append(f"{cid}: 未知 context（仅允许现有 9 个上下文）")
        for trigger in c.get("trigger_relations", []) or []:
            if trigger.get("predicate") not in lexicon["predicates"]:
                errors.append(f"{cid}: 非法 predicate '{trigger.get('predicate')}'")
            if trigger.get("object_name") not in lexicon["objects"]:
                errors.append(f"{cid}: 非法 object_name '{trigger.get('object_name')}'")
        for ppe in c.get("required_ppe", []) or []:
            if ppe not in lexicon["ppe"] and ppe not in lexicon["ppe_aliases"].values():
                errors.append(f"{cid}: 非法 PPE '{ppe}'")
        if c.get("match_mode") in ("any", "all") and not c.get("trigger_relations"):
            warnings.append(f"{cid}: 非 default 规则没有 trigger_relations，将永远不触发")

    return {"valid": not errors, "errors": errors, "warnings": warnings}
