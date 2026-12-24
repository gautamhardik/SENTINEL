"""
Custom exception hierarchy for the fraud_detection package.
"""


class FraudDetectionBaseException(Exception):
    """Base class for all fraud_detection package errors."""


class ConfigurationError(FraudDetectionBaseException):
    """Raised when configuration files or environment settings are invalid."""


class ArtifactNotFoundError(FraudDetectionBaseException):
    """Raised when a required model artifact is missing, unreadable or fails its checksum."""


class SchemaMismatchError(FraudDetectionBaseException):
    """Raised when engineered features do not match the model's feature schema."""


class FeatureValidationError(FraudDetectionBaseException):
    """Raised when an incoming transaction fails validation."""


class DuplicateTransactionError(FraudDetectionBaseException):
    """Raised when a transaction id is reused for a different transaction."""


class HistoryStoreError(FraudDetectionBaseException):
    """Raised when the transaction history store cannot be read or written."""


class CalibrationError(FraudDetectionBaseException):
    """Raised when probability calibration fails."""


class PredictionEngineError(FraudDetectionBaseException):
    """Raised when scoring or the inference pipeline fails."""


class ModelVersionError(FraudDetectionBaseException):
    """Raised when the active registry version pointer is invalid or corrupted."""
