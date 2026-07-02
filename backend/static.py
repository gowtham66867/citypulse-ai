"""Mounts the frontend as static files so the single Docker image serves both."""
import os
from fastapi.staticfiles import StaticFiles
from .main import app

FRONTEND = os.path.join(os.path.dirname(__file__), "..", "frontend")
app.mount("/", StaticFiles(directory=FRONTEND, html=True), name="frontend")
