"""Rule source API: document parse -> NER -> compile -> validate -> publish.

Simplified single-module pipeline per the personal-demo design (doc section
33-44): the active rules JSON is the sole runtime bridge.
"""

import os
import tempfile
import time
import uuid

from flask import Blueprint, current_app, request
from werkzeug.utils import secure_filename

from app.services import document_parse_service, qwen_adapter
from app.services import rule_extraction_client
from app.services import rule_compiler, rule_validation_service
from app.services import rule_publish_service
from app.utils.auth import login_required
from app.utils.response import error, success

rule_source_bp = Blueprint("rule_source", __name__)

ALLOWED_DOC_EXTENSIONS = {"pdf", "txt", "md", "docx"}

# In-memory session store (single-user demo scope).
_sessions: dict[str, dict] = {}


@rule_source_bp.route("/status", methods=["GET"])
@login_required
def status():
    return success({
        "qwen_configured": qwen_adapter.is_configured(),
        "qwen_model": qwen_adapter._config()["model"],
        "qwen_source": qwen_adapter.current_source(),
        "ner_service": rule_extraction_client.health(),
        "active_sha256": _active_sha(),
    })


# ── LLM provider configuration (key stored encrypted, never returned) ──────

@rule_source_bp.route("/llm-config", methods=["GET"])
@login_required
def llm_config_get():
    from app.extensions import db
    from app.models.llm import LLMProvider

    provider = db.session.query(LLMProvider).order_by(LLMProvider.id.desc()).first()
    return success({
        "provider": provider.to_dict() if provider else None,
        "source": qwen_adapter.current_source(),
    })


@rule_source_bp.route("/llm-config", methods=["POST"])
@login_required
def llm_config_set():
    data = request.get_json() or {}
    name = (data.get("name") or "").strip()
    base_url = (data.get("baseUrl") or "").strip()
    model = (data.get("model") or "").strip()
    api_key = (data.get("apiKey") or "").strip()

    if not name or not base_url or not model:
        return error("名称、Base URL 和模型名称为必填项", 400)
    existing = _llm_existing()
    if not api_key and not (existing and existing.api_key_encrypted):
        return error("请填写 API Key", 400)

    from app.services import llm_config_service
    provider = llm_config_service.set_config(
        name=name, base_url=base_url, model=model,
        api_key=api_key or None, is_active=True,
    )
    return success(provider.to_dict(), msg="大模型配置已保存（密钥已加密存储）")


@rule_source_bp.route("/llm-config/test", methods=["POST"])
@login_required
def llm_config_test():
    from app.services import llm_config_service

    data = request.get_json() or {}
    # Allow testing an unsaved key without persisting it.
    if data.get("apiKey"):
        from app.models.llm import LLMProvider
        temp = LLMProvider(
            name="temp", base_url=(data.get("baseUrl") or "").strip(),
            model=(data.get("model") or "").strip(),
        )
        ciphertext, fingerprint = llm_config_service.encrypt_key(data["apiKey"].strip())
        temp.api_key_encrypted = ciphertext
        temp.api_key_fingerprint = fingerprint
        result = llm_config_service.test_connectivity(temp)
        return success(result)

    provider = _llm_existing()
    if provider is None or not provider.api_key_encrypted:
        return error("尚未配置 API Key", 400)
    return success(llm_config_service.test_connectivity(provider))


def _llm_existing():
    from app.extensions import db
    from app.models.llm import LLMProvider
    return db.session.query(LLMProvider).order_by(LLMProvider.id.desc()).first()


def _active_sha():
    from app.services.rule_publish_service import ACTIVE_PATH
    if not ACTIVE_PATH.exists():
        return None
    import hashlib
    h = hashlib.sha256()
    with open(ACTIVE_PATH, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@rule_source_bp.route("/upload-document", methods=["POST"])
@login_required
def upload_document():
    if "file" not in request.files:
        return error("请上传规范文档", 400)
    file = request.files["file"]
    original_name = file.filename or "document"
    ext = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    name = secure_filename(original_name) or f"document.{ext}"
    if ext not in ALLOWED_DOC_EXTENSIONS:
        return error("仅支持 pdf/txt/md/docx", 400)

    doc_dir = os.path.join(current_app.config["UPLOAD_FOLDER"], "rule_documents")
    os.makedirs(doc_dir, exist_ok=True)
    save_path = os.path.join(doc_dir, f"{uuid.uuid4().hex}.{ext}")
    file.save(save_path)

    try:
        pages = document_parse_service.extract_text(save_path)
    except Exception as exc:
        return error(f"文档解析失败: {exc}", 500)

    # Scanned pages (no text layer) -> OCR via vision model when available.
    scanned_pages = [p for p in pages if not p.get("has_text_layer", True)]
    ocr_used = 0
    ocr_failed = 0
    if scanned_pages and qwen_adapter.is_configured():
        for page in scanned_pages:
            try:
                image = document_parse_service.render_pdf_page_image(save_path, page["page_no"])
                result = qwen_adapter.ocr_page(image)
                page["text"] = result["text"]
                page["ocr"] = True
                ocr_used += 1
            except Exception:
                page["ocr_failed"] = True
                ocr_failed += 1
    elif scanned_pages:
        ocr_failed = len(scanned_pages)

    clauses = []
    for page in pages:
        for clause in document_parse_service.split_clauses(page["text"]):
            clauses.append({
                "clause_path": clause["clause_path"],
                "text": clause["text"],
                "page_no": page["page_no"],
            })

    session_id = uuid.uuid4().hex[:12]
    _sessions[session_id] = {
        "file_name": name,
        "save_path": save_path,
        "pages": pages,
        "clauses": clauses,
        "created_at": time.time(),
    }
    message = f"解析完成，共 {len(clauses)} 条条款"
    if scanned_pages:
        if ocr_used:
            message += f"；{ocr_used} 个扫描页已通过视觉模型 OCR"
        if ocr_failed:
            message += f"；{ocr_failed} 个扫描页 OCR 失败（未配置 key 或视觉模型不可用）"
    return success({
        "sessionId": session_id,
        "fileName": name,
        "pageCount": len(pages),
        "clauseCount": len(clauses),
        "clauses": clauses[:50],
        "scannedPages": len(scanned_pages),
        "ocrUsed": ocr_used,
        "ocrFailed": ocr_failed,
        "qwenConfigured": qwen_adapter.is_configured(),
    }, msg=message)


@rule_source_bp.route("/qwen-extract", methods=["POST"])
@login_required
def qwen_extract():
    data = request.get_json() or {}
    session_id = data.get("sessionId")
    clause_text = (data.get("text") or "").strip()

    if not clause_text and session_id:
        session = _sessions.get(session_id)
        if not session:
            return error("会话不存在", 404)
        index = int(data.get("clauseIndex", 0))
        if index >= len(session["clauses"]):
            return error("条款序号越界", 400)
        clause_text = session["clauses"][index]["text"]

    if not clause_text:
        return error("缺少条款文本", 400)
    if not qwen_adapter.is_configured():
        return error("QWEN_API_KEY 未配置（在 backend/.env 或环境变量中设置）", 400)

    try:
        result = qwen_adapter.extract_clause(clause_text)
    except Exception as exc:
        return error(f"Qwen 调用失败: {exc}", 502)

    session_id_key = session_id or "adhoc"
    _sessions.setdefault(session_id_key, {"clauses": []})
    return success(result, msg="条款结构抽取完成")


@rule_source_bp.route("/qwen-preannotate", methods=["POST"])
@login_required
def qwen_preannotate():
    data = request.get_json() or {}
    clause_text = (data.get("text") or "").strip()
    if not clause_text:
        return error("缺少条款文本", 400)
    if not qwen_adapter.is_configured():
        return error("QWEN_API_KEY 未配置", 400)
    try:
        result = qwen_adapter.preannotate(clause_text)
    except Exception as exc:
        return error(f"Qwen 调用失败: {exc}", 502)
    return success(result, msg="候选标注完成")


@rule_source_bp.route("/ner", methods=["POST"])
@login_required
def ner():
    data = request.get_json() or {}
    clause_text = (data.get("text") or "").strip()
    if not clause_text:
        return error("缺少条款文本", 400)
    try:
        result = rule_extraction_client.predict(clause_text, explain=bool(data.get("explain")))
    except Exception as exc:
        return error(str(exc), 502)
    return success(result, msg="要素识别完成")


@rule_source_bp.route("/ner-batch", methods=["POST"])
@login_required
def ner_batch():
    """Document-level batch NER: run entity extraction over every clause of
    the uploaded document (or explicit list). Returns per-clause entities."""
    data = request.get_json() or {}
    session_id = data.get("sessionId")
    session = _sessions.get(session_id)
    if not session:
        return error("会话不存在，请先上传文档", 404)

    clause_index = data.get("clauseIndexes")
    clauses = session["clauses"]
    if clause_index is not None:
        clauses = [clauses[i] for i in clause_index if i < len(clauses)]

    results = []
    errors = []
    for index, clause in enumerate(clauses):
        try:
            ner = rule_extraction_client.predict(clause["text"])
            results.append({
                "clauseIndex": session["clauses"].index(clause) if clause_index is not None else index,
                "clausePath": clause.get("clause_path", ""),
                "text": clause["text"],
                "pageNo": clause.get("page_no"),
                "entities": ner["entities"],
                "warnings": ner.get("warnings", []),
            })
        except Exception as exc:
            errors.append({"clausePath": clause.get("clause_path", ""), "error": str(exc)})

    session["ner_results"] = results
    return success({
        "total": len(results),
        "errorCount": len(errors),
        "errors": errors,
        "results": results,
    }, msg=f"批量要素识别完成：{len(results)} 条成功，{len(errors)} 条失败")


@rule_source_bp.route("/compose-batch", methods=["POST"])
@login_required
def compose_batch():
    """Document-level rule organisation: compile every clause with entities
    into a draft context, producing a full-document draft policy."""
    data = request.get_json() or {}
    session_id = data.get("sessionId")
    session = _sessions.get(session_id)
    if not session:
        return error("会话不存在", 404)

    ner_results = session.get("ner_results") or []
    if not ner_results:
        return error("请先执行批量要素识别", 400)

    # Merge into the current active policy: replace same-context rules that
    # get a new draft, keep the rest untouched.
    try:
        active = rule_publish_service.get_active()
    except FileNotFoundError:
        return error("活动规则文件不存在", 500)

    compiled = []
    inexecutable = []
    for item in ner_results:
        suggestion = rule_compiler.suggest_context(item["text"], item["entities"])
        provenance = {
            "document_name": session["file_name"],
            "clause_path": item.get("clausePath", ""),
            "source_text": item["text"][:200],
            "extractor": "candidate-path-full-construction seed-2026",
            "template_id": "PPE_CONTEXT_REQUIRED",
        }
        result = rule_compiler.compile_rule(
            item["text"], item["entities"], suggestion,
            template_id="PPE_CONTEXT_REQUIRED", provenance=provenance,
        )
        entry = {
            "clausePath": item.get("clausePath", ""),
            "text": item["text"],
            "contextId": result["context"]["context_id"],
            "suggestion": suggestion,
            "executable": result["executable"],
            "inexecutableReason": result["inexecutable_reason"],
            "context": result["context"],
        }
        if result["executable"]:
            compiled.append(entry)
        else:
            inexecutable.append(entry)

    # Group by context: keep the highest-priority executable draft per context.
    by_context = {}
    for entry in compiled:
        cid = entry["contextId"]
        existing = by_context.get(cid)
        if existing is None or entry["context"]["priority"] > existing["context"]["priority"]:
            by_context[cid] = entry

    # Build merged policy: start from active, override compiled contexts,
    # union required_ppe across clauses mapping to the same context.
    contexts = []
    for c in active.get("contexts", []):
        if c.get("context_id") in by_context:
            continue
        contexts.append(c)
    for cid, entry in by_context.items():
        context = dict(entry["context"])
        # Union PPE with the active rule's PPE (clause rules are additive).
        old = next((c for c in active.get("contexts", []) if c.get("context_id") == cid), None)
        if old:
            context["required_ppe"] = sorted(set(context.get("required_ppe", [])) | set(old.get("required_ppe", [])))
            if not context.get("trigger_relations") and old.get("trigger_relations"):
                context["trigger_relations"] = old["trigger_relations"]
        contexts.append(context)

    policy = {
        "meta": {
            "version": f"doc-{session_id}",
            "description": f"Compiled from {session['file_name']} ({len(compiled)} clauses)",
            "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "source_module": "rule_source_demo",
        },
        "default_safe_label": active.get("default_safe_label", "safe"),
        "contexts": contexts,
    }

    session["draft_policy"] = policy
    session["compiled"] = compiled
    session["inexecutable"] = inexecutable

    return success({
        "policy": policy,
        "compiledCount": len(compiled),
        "inexecutableCount": len(inexecutable),
        "compiled": [{k: v for k, v in e.items() if k != "context"} for e in compiled],
        "inexecutable": [{k: v for k, v in e.items() if k != "context"} for e in inexecutable],
    }, msg=f"文档级规则组织完成：{len(compiled)} 条可执行草稿，{len(inexecutable)} 条进入知识库")


@rule_source_bp.route("/compose", methods=["POST"])
@login_required
def compose():
    data = request.get_json() or {}
    clause_text = (data.get("text") or "").strip()
    entities = data.get("entities") or []
    template_id = data.get("templateId", "PPE_CONTEXT_REQUIRED")
    if not clause_text:
        return error("缺少条款文本", 400)
    if not entities:
        return error("缺少实体抽取结果", 400)

    suggestion = rule_compiler.suggest_context(clause_text, entities)
    provenance = {
        "document_name": data.get("documentName", ""),
        "clause_path": data.get("clausePath", ""),
        "source_text": clause_text,
        "extractor": "candidate-path-full-construction seed-2026",
        "template_id": template_id,
    }
    result = rule_compiler.compile_rule(
        clause_text, entities, suggestion,
        template_id=template_id, provenance=provenance,
    )
    result["suggestion"] = suggestion
    return success(result, msg="规则草稿已生成")


@rule_source_bp.route("/validate", methods=["POST"])
@login_required
def validate():
    data = request.get_json() or {}
    payload = data.get("policy")
    if payload is None:
        return error("缺少 policy 载荷", 400)
    result = rule_validation_service.validate_policy(payload)
    return success(result)


@rule_source_bp.route("/preview", methods=["POST"])
@login_required
def preview():
    """Validate & return a policy (document draft or single-context merge)
    without publishing."""
    data = request.get_json() or {}
    policy = data.get("policy")
    context = data.get("context")

    if policy is not None:
        validation = rule_validation_service.validate_policy(policy)
        return success({"policy": policy, "validation": validation})

    if not context:
        return error("缺少 policy 或 context", 400)
    try:
        active = rule_publish_service.get_active()
    except FileNotFoundError:
        return error("活动规则文件不存在", 500)

    merged = {"meta": {**active.get("meta", {}), "description": "draft preview"}, "default_safe_label": active.get("default_safe_label", "safe")}
    contexts = [c for c in active.get("contexts", []) if c.get("context_id") != context.get("context_id")]
    contexts.append(context)
    merged["contexts"] = contexts
    validation = rule_validation_service.validate_policy(merged)
    return success({"policy": merged, "validation": validation})


@rule_source_bp.route("/publish", methods=["POST"])
@login_required
def publish():
    data = request.get_json() or {}
    payload = data.get("policy")
    if payload is None:
        return error("缺少 policy 载荷", 400)

    validation = rule_validation_service.validate_policy(payload)
    if not validation["valid"]:
        return success({**validation, "published": False}, msg="校验未通过，未发布")

    # Smoke test: golden regression on the compiled policy in-process.
    smoke = _smoke_test(payload)
    if not smoke["passed"]:
        return success({**validation, "smoke": smoke, "published": False},
                       msg="冒烟测试未通过，未发布: " + "; ".join(smoke["failures"]))

    result = rule_publish_service.publish(payload, note=data.get("note", ""))
    # Mirror to MySQL hazard_rule table for the existing rules page.
    mirror_error = _mirror_to_mysql(payload)
    return success({**validation, "smoke": smoke, "published": True, "publish": result,
                    "mirror_error": mirror_error}, msg="规则已发布并生效")


def _smoke_test(policy: dict) -> dict:
    """Run golden regression cases against trigger relation matching."""
    import json as _json
    from pathlib import Path

    cases_path = Path(__file__).resolve().parent.parent.parent / "resources" / "rule_engine" / "regression_cases_v1.json"
    with open(cases_path, encoding="utf-8") as fh:
        cases = _json.load(fh)["cases"]

    contexts = policy.get("contexts", [])
    failures = []
    for case in cases:
        expected = case["expect_context"]
        matched = None
        best_priority = -1
        for context in contexts:
            if context.get("match_mode") == "default":
                continue
            triggers = context.get("trigger_relations", [])
            relations = case["scene_relations"]
            hit = any(
                any(t.get("predicate") == rel.get("predicate") and t.get("object_name") == rel.get("object_name")
                    for t in triggers)
                for rel in relations
            )
            if hit and context.get("priority", 0) > best_priority:
                matched = context.get("context_id")
                best_priority = context.get("priority", 0)
        matched = matched or "general_work"
        if matched != expected:
            failures.append(f"{case['name']}: 期望 {expected} 实际 {matched}")
    return {"passed": not failures, "failures": failures, "caseCount": len(cases)}


def _mirror_to_mysql(payload: dict) -> str | None:
    """Best-effort mirror of active JSON into the hazard_rule table."""
    try:
        from app.extensions import db
        from app.models.rule import HazardRule

        for context in payload.get("contexts", []):
            rule = HazardRule.query.filter_by(context_id=context.get("context_id")).first()
            if rule is None:
                rule = HazardRule(
                    rule_code=context.get("context_id"),
                    rule_name=context.get("context_text", ""),
                    rule_type="context_policy",
                    context_id=context.get("context_id"),
                )
                db.session.add(rule)
            rule.relation_type = context.get("relation_type")
            rule.priority = context.get("priority", 0)
            rule.rule_text = context.get("description", "")
            rule.match_mode = context.get("match_mode", "any")
            rule.trigger_relations_json = _json_dumps(context.get("trigger_relations", []))
            rule.required_ppe_json = _json_dumps(context.get("required_ppe", []))
            rule.version = "1.0.0"
        db.session.commit()
        return None
    except Exception as exc:
        db.session.rollback()
        return str(exc)


def _json_dumps(value):
    import json
    return json.dumps(value, ensure_ascii=False)


@rule_source_bp.route("/active", methods=["GET"])
@login_required
def active():
    try:
        payload = rule_publish_service.get_active()
    except FileNotFoundError:
        return error("活动规则文件不存在", 500)
    return success(payload)


@rule_source_bp.route("/versions", methods=["GET"])
@login_required
def versions():
    return success(rule_publish_service.list_versions())


@rule_source_bp.route("/rollback/<name>", methods=["POST"])
@login_required
def rollback(name):
    try:
        result = rule_publish_service.rollback(name)
    except FileNotFoundError as exc:
        return error(str(exc), 404)
    _mirror_to_mysql(rule_publish_service.get_active())
    return success(result, msg=f"已回滚到 {name}")
