"""
Detection service: loads registered YOLO models and runs inference.

Accepts a model_id, loads the corresponding YOLO checkpoint from
ModelRegistry, and returns per-image detection results (bbox, label,
confidence) for downstream use or direct API response.
"""

import json
import os
from typing import Any, Dict, List

from flask import current_app
from ultralytics import YOLO


# In-memory model cache: {model_id: (YOLO instance, config_dict)}
_MODEL_CACHE: Dict[int, tuple] = {}


def _get_model_from_registry(model_id: int):
    """Fetch model record from the database."""
    from app.models.model_registry import ModelRegistry

    model = ModelRegistry.query.get(model_id)
    if model is None:
        raise ValueError(f"模型 #{model_id} 不存在")
    if model.service_type != "yolo_detection":
        raise ValueError(f"模型 #{model_id} 不是 YOLO 检测模型 (当前类型: {model.service_type})")
    return model


def _load_yolo(model_id: int):
    """Load (or retrieve from cache) a YOLO model by registry id."""
    if model_id in _MODEL_CACHE:
        return _MODEL_CACHE[model_id]

    record = _get_model_from_registry(model_id)
    ckpt = record.checkpoint_path

    if not os.path.isabs(ckpt):
        backend_path = os.path.join(os.path.dirname(current_app.root_path), ckpt)
        ckpt = backend_path if os.path.isfile(backend_path) else os.path.join(current_app.config["CHECKPOINT_FOLDER"], ckpt)
    if not os.path.exists(ckpt):
        raise FileNotFoundError(f"Checkpoint 文件不存在: {ckpt}")

    yolo = YOLO(ckpt)
    config = json.loads(record.config_json) if record.config_json else {}
    _MODEL_CACHE[model_id] = (yolo, config)
    return _MODEL_CACHE[model_id]


def clear_model_cache(model_id: int = None):
    """Clear the in-memory model cache (useful after model update)."""
    if model_id is not None:
        _MODEL_CACHE.pop(model_id, None)
    else:
        _MODEL_CACHE.clear()


def detect_with_model(model_id: int, image_path: str) -> List[Dict[str, Any]]:
    """Run YOLO detection on a single image file.

    Returns a list of detection dicts, each containing:
      - labelName, labelId, bbox [x1,y1,x2,y2], confidence
    """
    yolo, config = _load_yolo(model_id)

    conf = float(config.get("confidenceThreshold", 0.25))
    iou = float(config.get("iouThreshold", 0.45))
    img_sz = int(config.get("imageSize", 640))

    results = yolo(image_path, conf=conf, iou=iou, imgsz=img_sz, verbose=False)

    detections = []
    if results and results[0].boxes is not None:
        boxes = results[0].boxes
        for i in range(len(boxes)):
            xyxy = boxes.xyxy[i].tolist()
            cls_id = int(boxes.cls[i].item())
            conf_val = float(boxes.conf[i].item())
            label = results[0].names.get(cls_id, str(cls_id))

            detections.append({
                "labelName": label,
                "labelId": cls_id,
                "bbox": [round(v, 2) for v in xyxy],
                "confidence": round(conf_val, 4),
            })

    return detections


# Keep the old mock interface for backward-compatible label maps
BEHAVIOR_CLASSES = [
    "climbing_scaffold_frame", "leaning_out", "standing_on_guardrail",
    "throwing_material", "leaning_outside_platform", "crossing_guardrail",
    "working_outside_guardrail", "climbing_cross_brace",
    "unsafe_step_off", "missing_step", "unstable_posture", "throwing_objects",
]

BEHAVIOR_LABELS = {
    "climbing_scaffold_frame": "攀爬脚手架框架",
    "leaning_out": "身体探出",
    "standing_on_guardrail": "站立在护栏上",
    "throwing_material": "抛掷物料",
    "leaning_outside_platform": "平台外探身",
    "crossing_guardrail": "翻越护栏",
    "working_outside_guardrail": "护栏外作业",
    "climbing_cross_brace": "攀爬交叉支撑",
    "unsafe_step_off": "不安全下步",
    "missing_step": "踏空",
    "unstable_posture": "不稳定姿势",
    "throwing_objects": "抛物行为",
}


def detect_single_image(image_path, image_name=None):
    """Run the real three-stage pipeline for the quick detection endpoint."""
    from app.services.algorithm_adapters import get_algorithm_adapters
    result = get_algorithm_adapters().run_full_pipeline(str(image_path), os.path.splitext(os.path.basename(image_path))[0])
    detections = []
    for worker in result["hazard_result"].get("worker_results", []):
        box = worker["worker_bbox_xyxy"]
        label = worker.get("unsafe_behavior_category") or worker["pred_major_label"]
        detections.append({
            "workerBbox": f"{box[0]},{box[1]},{max(0,box[2]-box[0])},{max(0,box[3]-box[1])}",
            "primaryBehavior": label, "primaryBehaviorLabel": BEHAVIOR_LABELS.get(label, label),
            "confidence": worker["pred_score"],
            "behaviorProbs": {row["label"]:row["score"] for row in worker.get("topk", [])},
            "riskProbs": {}, "riskSeverity": worker["pred_score"],
        })
    return {"image_name": image_name or os.path.basename(image_path), "detections": detections,
        "totalWorkers": len(detections), "unsafeCount": result["hazard_result"]["image_level_result"]["unsafe_worker_count"],
        "pipeline": result}
