"""
Application configuration from configs/app.yaml, with LOG_LEVEL taken from the environment if set.
"""
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from fraud_detection.exceptions import ConfigurationError

PROJECT_ROOT = Path(os.getenv("SENTINEL_HOME") or Path(__file__).resolve().parents[3])


class AppConfig:
    """Typed view of configs/app.yaml."""

    def __init__(self, config_path: Optional[Path] = None):
        self.config_path = Path(config_path or PROJECT_ROOT / "configs" / "app.yaml")
        raw = self._load_yaml(self.config_path)
        model, logging_section = raw.get("model", {}), raw.get("logging", {})

        self.registry_pointer_path: Path = PROJECT_ROOT / model.get("active_registry_pointer", "models/registry.json")
        self.log_level: str = os.getenv("LOG_LEVEL") or logging_section.get("level", "INFO")
        self.mask_sensitive: bool = logging_section.get("mask_sensitive_fields", True)
        self.sensitive_keys: List[str] = logging_section.get("sensitive_keys", ["card_number", "ssn", "cvv"])

    @staticmethod
    def _load_yaml(path: Path) -> Dict[str, Any]:
        try:
            loaded = yaml.safe_load(path.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise ConfigurationError(f"Cannot read configuration file {path}: {exc}") from exc
        if not isinstance(loaded, dict):
            raise ConfigurationError(f"Configuration file {path} must contain a mapping.")
        return loaded
