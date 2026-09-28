"""Configuration values for project analytics."""

import os

DEFAULT_KTI = 0.75
KTI_ENVIRONMENT_VARIABLE = "CONTROL_POINT_ANALYTICS_KTI"


def load_kti() -> float:
    """Load and validate the technical utilization coefficient from the environment."""
    raw_kti = os.getenv(KTI_ENVIRONMENT_VARIABLE)
    if raw_kti is None:
        return DEFAULT_KTI

    try:
        kti = float(raw_kti)
    except ValueError as error:
        message = f"{KTI_ENVIRONMENT_VARIABLE} must be a number"
        raise ValueError(message) from error

    if not 0 < kti <= 1:
        message = f"{KTI_ENVIRONMENT_VARIABLE} must be greater than 0 and at most 1"
        raise ValueError(message)
    return kti
