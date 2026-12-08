"""Inference geometry residual with the same features and logits as R3 training."""
from pathlib import Path
import json
import torch
from torch import nn
from services.scene_graph_service.app.modules.relation_predictors_lite import PENETHTCLLite

def _box_geometry(proposal, pair_idx):
    """Return scale-invariant geometry features for every ordered object pair."""
    boxes = proposal.convert("xyxy").bbox
    subject = boxes[pair_idx[:, 0]]
    obj = boxes[pair_idx[:, 1]]
    width = subject.new_tensor(float(proposal.size[0])).clamp_min(1.0)
    height = subject.new_tensor(float(proposal.size[1])).clamp_min(1.0)
    diagonal = torch.sqrt(width.pow(2) + height.pow(2)).clamp_min(1.0)

    subject_wh = (subject[:, 2:] - subject[:, :2] + 1.0).clamp_min(1.0)
    object_wh = (obj[:, 2:] - obj[:, :2] + 1.0).clamp_min(1.0)
    subject_center = (subject[:, :2] + subject[:, 2:]) * 0.5
    object_center = (obj[:, :2] + obj[:, 2:]) * 0.5
    center_delta = object_center - subject_center
    center_distance = torch.sqrt(center_delta.pow(2).sum(dim=1))

    gap_x = torch.max(subject[:, 0] - obj[:, 2], obj[:, 0] - subject[:, 2]).clamp_min(0.0)
    gap_y = torch.max(subject[:, 1] - obj[:, 3], obj[:, 1] - subject[:, 3]).clamp_min(0.0)
    edge_gap = torch.sqrt(gap_x.pow(2) + gap_y.pow(2))

    intersection_min = torch.max(subject[:, :2], obj[:, :2])
    intersection_max = torch.min(subject[:, 2:], obj[:, 2:])
    intersection_wh = (intersection_max - intersection_min + 1.0).clamp_min(0.0)
    intersection = intersection_wh.prod(dim=1)
    subject_area = subject_wh.prod(dim=1)
    object_area = object_wh.prod(dim=1)
    iou = intersection / (subject_area + object_area - intersection).clamp_min(1.0)

    subject_foot = torch.stack((subject_center[:, 0], subject[:, 3]), dim=1)
    foot_dx = torch.max(obj[:, 0] - subject_foot[:, 0], subject_foot[:, 0] - obj[:, 2]).clamp_min(0.0)
    foot_dy = torch.max(obj[:, 1] - subject_foot[:, 1], subject_foot[:, 1] - obj[:, 3]).clamp_min(0.0)
    foot_to_object = torch.sqrt(foot_dx.pow(2) + foot_dy.pow(2)) / subject_wh[:, 1]

    relative_width = torch.log(object_wh[:, 0] / subject_wh[:, 0])
    relative_height = torch.log(object_wh[:, 1] / subject_wh[:, 1])
    relative_area = torch.log(object_area / subject_area)
    features = torch.stack(
        (
            center_delta[:, 0] / width,
            center_delta[:, 1] / height,
            center_distance / diagonal,
            edge_gap / diagonal,
            iou,
            relative_width,
            relative_height,
            relative_area,
            foot_to_object,
        ),
        dim=1,
    )
    return features.clamp(min=-5.0, max=5.0)


def build_geometry_features(proposals, rel_pair_idxs):
    parts = [_box_geometry(proposal, pairs) for proposal, pairs in zip(proposals, rel_pair_idxs)]
    if not parts:
        raise ValueError("Geometry patch received no proposal groups.")
    return torch.cat(parts, dim=0)


class PENETHTCLGeometryLite(PENETHTCLLite):
    def __init__(self, cfg, in_channels, obj_classes, rel_classes, *, geometry_config_file):
        super().__init__(cfg, in_channels, obj_classes, rel_classes)
        if not geometry_config_file:
            raise ValueError("R3 geometry_config_file is required")
        patch = json.loads(Path(geometry_config_file).read_text(encoding="utf-8-sig"))
        self.geometry_enabled = bool(patch["enabled"])
        self.geometry_max_delta = float(patch["max_logit_delta"])
        hidden = int(patch["hidden_dim"])
        if hidden <= 0 or self.geometry_max_delta <= 0:
            raise ValueError("Invalid R3 geometry settings")
        self.near_index = rel_classes.index(patch["near_predicate"])
        self.next_to_index = rel_classes.index(patch["next_to_predicate"])
        self.geometry_mlp = nn.Sequential(nn.Linear(9, hidden), nn.ReLU(inplace=True), nn.Linear(hidden, 1))

    def forward(self, proposals, rel_pair_idxs, *args, **kwargs):
        entity_logits, relation_logits, extra = super().forward(proposals, rel_pair_idxs, *args, **kwargs)
        logits = torch.cat(relation_logits, dim=0)
        if logits.numel() and self.geometry_enabled:
            geometry = build_geometry_features(proposals, rel_pair_idxs).to(dtype=logits.dtype)
            delta = self.geometry_max_delta * torch.tanh(self.geometry_mlp(geometry).squeeze(1))
            adjusted = logits.clone()
            adjusted[:, self.near_index] += delta
            adjusted[:, self.next_to_index] -= delta
            relation_logits = list(adjusted.split([len(pairs) for pairs in rel_pair_idxs], dim=0))
        return entity_logits, relation_logits, extra
