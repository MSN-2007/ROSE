"""
connectors/__init__.py — ROSE Data Source Connectors
"""

from .connector_manager import get_connector_manager

__all__ = ["get_connector_manager"]
