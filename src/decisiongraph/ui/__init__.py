"""Local static 3D UI server for DecisionGraph (zero CDN, offline-first)."""

from decisiongraph.ui.server import create_server, serve_ui

__all__ = ["create_server", "serve_ui"]
