"""
Artifacts are loaded only if they match their registered checksum.
"""
import json
import shutil
from pathlib import Path

import pytest

from fraud_detection.artifacts import ArtifactManager
from fraud_detection.exceptions import ArtifactNotFoundError, ModelVersionError
from fraud_detection.registry import ArtifactLoader

MODELS = Path(__file__).resolve().parents[1] / "models"


@pytest.fixture
def copy(tmp_path):
    shutil.copytree(MODELS / "champion", tmp_path / "models" / "champion")
    shutil.copy(MODELS / "registry.json", tmp_path / "models" / "registry.json")
    return tmp_path / "models"


def test_shipped_artifacts_are_complete_and_unmodified():
    manager = ArtifactManager()
    for key in manager.registry_meta["artifacts"]:
        assert manager.get_path(key).is_file()


def test_modified_or_missing_artifact_is_refused(copy):
    loader = ArtifactLoader(ArtifactManager(copy / "registry.json"))
    model = copy / "champion" / "model_v1.joblib"
    model.write_bytes(model.read_bytes() + b"\0")
    with pytest.raises(ArtifactNotFoundError, match="checksum"):
        loader.load_assets()
    model.unlink()
    with pytest.raises(ArtifactNotFoundError, match="missing"):
        loader.load_assets()


def test_checksum_of_json_ignores_line_endings(copy):
    path = copy / "champion" / "threshold_v1.json"
    path.write_bytes(path.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
    ArtifactManager(copy / "registry.json").get_path("threshold")


def test_incomplete_registry_is_refused(copy):
    registry = json.loads((copy / "registry.json").read_text())
    del registry["sha256"]
    (copy / "registry.json").write_text(json.dumps(registry))
    with pytest.raises(ModelVersionError, match="sha256"):
        ArtifactManager(copy / "registry.json")
