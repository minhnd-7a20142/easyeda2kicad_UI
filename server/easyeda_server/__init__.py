"""Web service for importing EasyEDA parts into a Git-backed Altium library."""

from .web import create_app

__all__ = ["create_app"]
