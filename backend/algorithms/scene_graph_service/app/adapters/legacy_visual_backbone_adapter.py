from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import torch

from ...bootstrap_runtime import bootstrap_runtime

bootstrap_runtime()

from maskrcnn_benchmark.config import cfg as default_cfg
from maskrcnn_benchmark.modeling.backbone import build_backbone
from maskrcnn_benchmark.structures.image_list import to_image_list


@dataclass
class LegacyVisualBackboneConfig:
    config_file: str
    opts_config_file: str = ""
    weight_file: str = ""
    device: str = "cpu"
    glove_dir: str = ""
    img_dir: str = ""
    roidb_file: str = ""
    dict_file: str = ""
    image_file: str = ""
    conflict_groups_json: str = ""


class LegacyVisualBackboneAdapter:
    """Build the configured backbone only; detection and relations are service owned."""

    def __init__(self, runtime_config: LegacyVisualBackboneConfig,
                 checkpoint_state_dict: dict[str, Any] | None = None) -> None:
        self.runtime_config = runtime_config
        cfg = default_cfg.clone()
        cfg.defrost()
        cfg.set_new_allowed(True)
        cfg.merge_from_file(runtime_config.config_file)
        if runtime_config.opts_config_file:
            cfg.merge_from_file(runtime_config.opts_config_file)
        cfg.MODEL.DEVICE = runtime_config.device
        cfg.MODEL.WEIGHT = runtime_config.weight_file
        cfg.MODEL.Feature_Generation_Mode = False
        if runtime_config.glove_dir:
            cfg.GLOVE_DIR = runtime_config.glove_dir
        if runtime_config.conflict_groups_json:
            cfg.MODEL.CONFLICT_REENTRY.GROUPS_JSON = runtime_config.conflict_groups_json
        cfg.freeze()
        self.cfg_snapshot = cfg
        self.model = build_backbone(cfg)
        if checkpoint_state_dict is None:
            checkpoint = torch.load(runtime_config.weight_file, map_location="cpu", weights_only=False)
            checkpoint_state_dict = checkpoint.get("model", checkpoint)
        state = {key[len("backbone."):]: value for key, value in checkpoint_state_dict.items()
                 if key.startswith("backbone.")}
        loaded = self.model.load_state_dict(state, strict=True)
        self.load_summary = {"missing_keys": list(loaded.missing_keys),
                             "unexpected_keys": list(loaded.unexpected_keys),
                             "num_checkpoint_keys": len(state)}
        self.model.to(self.device).eval()

    @property
    def device(self) -> torch.device:
        return torch.device(self.cfg_snapshot.MODEL.DEVICE)

    def extract_backbone_features(self, image_tensor: torch.Tensor) -> list[torch.Tensor]:
        with torch.no_grad():
            image_list = to_image_list([image_tensor.to(self.device)],
                size_divisible=int(self.cfg_snapshot.DATALOADER.SIZE_DIVISIBILITY))
            features = self.model(image_list.tensors)
        return [features] if isinstance(features, torch.Tensor) else list(features)
