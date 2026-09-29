"""ASGI composition root for the Control Point runtime."""

from control_point.api import create_app
from control_point.constants import load_environment
from control_point.web_interface.ui import mount_ui

load_environment()

app = create_app()
mount_ui(app)
