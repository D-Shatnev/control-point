"""ASGI entry point for an API-only Control Point deployment."""

from control_point.api.app import app

__all__ = ["app"]
