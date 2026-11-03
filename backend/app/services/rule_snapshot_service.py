"""Snapshots are the versioned JSON files under rules/versions (see
rule_publish_service). This module provides read helpers so other code does
not hardcode paths."""

from pathlib import Path

from app.services.rule_publish_service import RULES_ROOT, VERSIONS_DIR, ACTIVE_PATH


def active_path() -> Path:
    return ACTIVE_PATH


def versions_dir() -> Path:
    return VERSIONS_DIR


def read_active() -> dict:
    from app.services.rule_publish_service import get_active

    return get_active()
