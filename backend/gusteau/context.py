"""Process-wide clients, created on first use and reused across Function invocations."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from .config import Settings, get_settings
from .local_store import LocalStore
from .search_index import RecipeIndex
from .storage import Store


@dataclass
class Context:
    settings: Settings
    store: Store
    index: RecipeIndex


_lock = threading.Lock()
_context: Context | None = None


def get_context() -> Context:
    """Build the clients and make sure containers, tables, and the index exist (once per process)."""
    global _context
    if _context is None:
        with _lock:
            if _context is None:
                settings = get_settings()
                store = LocalStore(settings) if settings.storage_connection_string == "local" else Store(settings)
                index = RecipeIndex(settings)
                store.ensure_resources()
                index.ensure_index()
                _context = Context(settings, store, index)
    return _context
