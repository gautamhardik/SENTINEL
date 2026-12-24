"""
Application configuration.
"""
import pytest

from fraud_detection.config import AppConfig
from fraud_detection.exceptions import ConfigurationError


def test_shipped_configuration(monkeypatch):
    monkeypatch.delenv("LOG_LEVEL", raising=False)
    config = AppConfig()
    assert config.registry_pointer_path.is_file()
    assert config.log_level == "INFO"
    monkeypatch.setenv("LOG_LEVEL", "DEBUG")
    assert AppConfig().log_level == "DEBUG"


def test_missing_or_broken_configuration_raises(tmp_path):
    with pytest.raises(ConfigurationError):
        AppConfig(tmp_path / "absent.yaml")
    (tmp_path / "bad.yaml").write_text("just text")
    with pytest.raises(ConfigurationError):
        AppConfig(tmp_path / "bad.yaml")
