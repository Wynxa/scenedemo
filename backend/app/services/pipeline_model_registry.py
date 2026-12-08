import json
import logging
from pathlib import Path

from app.extensions import db
from app.models.model_registry import ModelRegistry
from app.services.algorithm_runtime import load_algorithm_runtime_config


LOGGER = logging.getLogger(__name__)


PIPELINE_COMPONENTS = (
    ("pipeline_stw_ppe", "STW-YOLO", "detector", ("detector", "runtime_config", "models", "stw_ppe", "weight_path")),
    ("pipeline_yolo_general", "通用 YOLO", "detector", ("detector", "runtime_config", "models", "yolo_general", "weight_path")),
    ("pipeline_scene_graph", "HTCL 场景图模型", "scene_graph", ("scene_graph", "runtime_config", "paths", "weight_file")),
    ("pipeline_hazard_reasoning", "双编码器危险推理模型", "reasoning", ("hazard_reasoning", "runtime_config", "paths", "checkpoint")),
)
PIPELINE_MODEL_TYPES = tuple(component[0] for component in PIPELINE_COMPONENTS)


def _configured_path(config, keys):
    value = config
    for key in keys:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return Path(value) if isinstance(value, str) and value.strip() else None


def _display_checkpoint(path, project_root):
    if path.is_absolute() and path.is_relative_to(project_root):
        return path.relative_to(project_root).as_posix()
    return path.as_posix()


def sync_pipeline_model_records():
    """Mirror the configured pipeline weight references into the model registry."""
    try:
        runtime = load_algorithm_runtime_config()
    except FileNotFoundError:
        return False
    except (OSError, ValueError) as exc:
        LOGGER.warning("Unable to mirror pipeline models: %s", exc)
        return False

    existing = {
        row.service_type: row
        for row in ModelRegistry.query.filter(ModelRegistry.service_type.in_(PIPELINE_MODEL_TYPES)).all()
    }
    changed = False
    for service_type, name, stage, config_path in PIPELINE_COMPONENTS:
        row = existing.get(service_type)
        checkpoint = _configured_path(runtime.raw, config_path)
        if checkpoint is None:
            if row is not None and row.status != "archived":
                row.status = "archived"
                changed = True
            continue

        values = {
            "name": name,
            "version": "runtime",
            "checkpoint_path": _display_checkpoint(checkpoint, runtime.backend_root.parent),
            "config_json": json.dumps(
                {"pipelineStage": stage, "runtimeConfigKey": ".".join(config_path)},
                ensure_ascii=False,
            ),
            "runtime_type": "local_python",
            "status": "active",
        }
        if row is None:
            db.session.add(ModelRegistry(service_type=service_type, **values))
            changed = True
        else:
            for field, value in values.items():
                if getattr(row, field) != value:
                    setattr(row, field, value)
                    changed = True
    return changed

