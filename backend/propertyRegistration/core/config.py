"""Backwards-compatible re-export: settings now live in core.settings."""
from core.settings import Settings, get_settings

__all__ = ["Settings", "get_settings"]
