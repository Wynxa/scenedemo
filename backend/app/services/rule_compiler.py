"""Deterministic rule compiler: entities -> 8-field runtime policy context."""

import json
from pathlib import Path

RESOURCES = Path(__file__).resolve().parent.parent.parent / "resources" / "rule_engine"


def _load(name):
    with open(RESOURCES / name, encoding="utf-8") as fh:
        return json.load(fh)


def _catalog():
    return _load("context_catalog_v1.json")


def _lexicon():
    return _load("visual_predicates_v1.json")


def suggest_context(text: str, entities: list[dict]) -> dict:
    """Score the 9 known contexts against clause text and detected SCENE entities."""
    lowered = text.lower()
    catalog = _catalog()
    scores = {}
    for entry in catalog["contexts"]:
        score = 0
        for kw in entry["keywords"]:
            if kw in text or kw.lower() in lowered:
                score += 2
        for entity in entities:
            if entity["type"] == "SCENE":
                for kw in entry["keywords"]:
                    if kw in entity["text"]:
                        score += 3
        scores[entry["context_id"]] = score
    ranked = sorted(scores.items(), key=lambda kv: kv[1], reverse=True)
    best_id, best_score = ranked[0]
    entry = next(c for c in catalog["contexts"] if c["context_id"] == best_id)
    return {
        "context_id": best_id,
        "score": best_score,
        "relation_type": entry["relation_type"],
        "default_priority": entry["default_priority"],
        "ranked": ranked,
    }


def _map_ppe(entity_text: str, lexicon: dict) -> str | None:
    for alias, canonical in lexicon.get("ppe_aliases", {}).items():
        if alias in entity_text:
            return canonical
    lowered = entity_text.lower()
    for ppe in lexicon.get("ppe", []):
        if ppe in lowered:
            return ppe
    return None


def _map_trigger(action_text: str, object_text: str, lexicon: dict):
    predicate = None
    for alias, canonical in lexicon.get("predicate_aliases", {}).items():
        if alias in action_text:
            predicate = canonical
            break
    object_name = None
    for alias, canonical in lexicon.get("object_aliases", {}).items():
        if alias in object_text:
            object_name = canonical
            break
    if predicate and object_name:
        return {"predicate": predicate, "object_name": object_name}
    return None


def compile_rule(clause_text: str, entities: list[dict], context_suggestion: dict,
                 template_id: str = "PPE_CONTEXT_REQUIRED", provenance: dict | None = None) -> dict:
    """Produce an 8-field runtime context (draft) from extracted entities."""
    lexicon = _lexicon()

    required_ppe: list[str] = []
    triggers: list[dict] = []
    negation = False

    for entity in entities:
        etype, etext = entity["type"], entity["text"]
        if etype == "CONSTRAINT" and any(w in etext for w in ("不得", "严禁", "禁止", "未")):
            negation = True
        if etype == "ACTION":
            ppe = None
            if etype in ("ACTION", "OBJECT"):
                pass
        if etype == "OBJECT":
            ppe = _map_ppe(etext, lexicon)
            if ppe:
                # Look back for the佩戴-type ACTION preceding this object.
                required_ppe.append(ppe)
        if etype == "ACTION" and entities:
            for other in entities:
                if other["type"] == "OBJECT":
                    trigger = _map_trigger(etext, other["text"], lexicon)
                    if trigger and trigger not in triggers:
                        triggers.append(trigger)

    context_id = context_suggestion["context_id"]
    is_default = context_id == "general_work"

    context = {
        "context_id": context_id,
        "context_text": context_id.replace("_", " "),
        "relation_type": context_suggestion["relation_type"],
        "priority": context_suggestion["default_priority"],
        "description": clause_text[:120],
        "match_mode": "default" if is_default else "any",
        "trigger_relations": triggers if (triggers and not is_default) else [],
        "required_ppe": sorted(set(required_ppe)),
    }
    if provenance:
        context["provenance"] = provenance

    # Template / executability decision.
    executable = True
    inexecutable_reason = None
    if template_id == "KNOWLEDGE_ONLY":
        executable = False
        inexecutable_reason = "指定为知识库规则"
    elif not context["required_ppe"] and not context["trigger_relations"] and not is_default:
        executable = False
        inexecutable_reason = "没有可映射的 PPE 或视觉触发关系"
    elif negation and not context["required_ppe"]:
        executable = False
        inexecutable_reason = "否定约束缺少可映射的 PPE 对象"

    return {
        "context": context,
        "template_id": template_id,
        "negation_detected": negation,
        "executable": executable,
        "inexecutable_reason": inexecutable_reason,
    }
