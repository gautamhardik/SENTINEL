"""
Artifact manager: resolves and verifies the model files named in models/registry.json.
"""
import hashlib
import json
import os
from pathlib import Path
from typing import Any, Dict, Optional

from fraud_detection.exceptions import ArtifactNotFoundError, ModelVersionError

PROJECT_ROOT = Path(os.getenv("SENTINEL_HOME") or Path(__file__).resolve().parents[3])


def sha256_of(path: Path) -> str:
    """SHA-256 of a file, independent of line-ending conversion for JSON files."""
    data = path.read_bytes()
    if path.suffix == ".json":
        data = data.replace(b"\r\n", b"\n")
    return hashlib.sha256(data).hexdigest()


class ArtifactManager:
    """
    Resolves artifact paths and checks each file against the checksum in the registry.

    Joblib files execute code when loaded, so an artifact without a matching checksum is refused.
    """

    def __init__(self, registry_pointer_path: Optional[Path] = None):
        self.registry_path = Path(registry_pointer_path or PROJECT_ROOT / "models" / "registry.json")
        self.registry_meta = self._load_registry()
        self.model_dir = self.registry_path.parent.parent / self.registry_meta["artifact_directory"]

    def _load_registry(self) -> Dict[str, Any]:
        try:
            registry = json.loads(self.registry_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise ModelVersionError(f"Cannot read model registry {self.registry_path}: {exc}") from exc
        for key in ("champion_model_version", "artifact_directory", "artifacts", "sha256"):
            if key not in registry:
                raise ModelVersionError(f"Model registry has no '{key}' entry.")
        return registry

    @property
    def version(self) -> str:
        return str(self.registry_meta["champion_model_version"])

    def get_path(self, asset_key: str) -> Path:
        """Returns the path of an artifact after verifying that it exists and is unmodified."""
        filename = self.registry_meta["artifacts"].get(asset_key)
        if not filename:
            raise ArtifactNotFoundError(f"Artifact '{asset_key}' is not listed in the model registry.")
        path = self.model_dir / filename
        if not path.is_file():
            raise ArtifactNotFoundError(f"Artifact '{asset_key}' is missing: {path}")
        if sha256_of(path) != self.registry_meta["sha256"].get(filename):
            raise ArtifactNotFoundError(f"Artifact '{asset_key}' does not match its registered checksum: {path}")
        return path
