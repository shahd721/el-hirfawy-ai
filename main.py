"""
Compatibility entry point for deployments using uvicorn main:app.

The unified FastAPI application is defined in app.main.
It includes OCR, Face Matching, Chatbot, and Pricing endpoints.
"""

from app.main import app, create_app

__all__ = ["app", "create_app"]