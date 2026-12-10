"""A file-backed stand-in for Azure Storage, for local development and tests (AZURE_STORAGE_CONNECTION_STRING=local).

It implements only the calls `Store` makes, so the storage logic itself is shared. Never used in Azure.
"""

from __future__ import annotations

import json
import threading
from pathlib import Path
from typing import Any

from azure.core.exceptions import ResourceNotFoundError
from azure.data.tables import UpdateMode

from .config import Settings
from .storage import Store

ROOT = Path(__file__).resolve().parents[2] / ".localdata"


class FileTable:
    def __init__(self, path: Path):
        self._path = path
        self._lock = threading.Lock()
        self._rows: dict[str, dict[str, Any]] = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}

    def _save(self) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(json.dumps(self._rows), encoding="utf-8")

    def upsert_entity(self, entity: dict[str, Any], mode: UpdateMode = UpdateMode.MERGE) -> None:
        with self._lock:
            key = f"{entity['PartitionKey']}|{entity['RowKey']}"
            self._rows[key] = {**(self._rows.get(key, {}) if mode == UpdateMode.MERGE else {}), **entity}
            self._save()

    create_entity = upsert_entity
    update_entity = upsert_entity

    def get_entity(self, partition: str, row: str) -> dict[str, Any]:
        try:
            return dict(self._rows[f"{partition}|{row}"])
        except KeyError as exc:
            raise ResourceNotFoundError("not found") from exc

    def query_entities(self, _filter: str, parameters: dict[str, Any]) -> list[dict[str, Any]]:
        return [dict(r) for r in list(self._rows.values()) if r["PartitionKey"] == parameters["pk"]]


class LocalStore(Store):
    def __init__(self, settings: Settings, root: Path = ROOT):  # deliberately skips Store.__init__, which connects to Azure
        self.settings = settings
        self._root = root
        self.recipes = FileTable(root / "recipes.table.json")
        self.sessions = FileTable(root / "sessions.table.json")
        self.messages = FileTable(root / "messages.table.json")

    def ensure_resources(self) -> None:
        for name in (self.settings.recipes_container, self.settings.raw_container):
            (self._root / name).mkdir(parents=True, exist_ok=True)

    def _put_json(self, container: str, path: str, data: dict[str, Any]) -> None:
        (self._root / container / path).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    def _get_json(self, container: str, path: str) -> dict[str, Any]:
        try:
            return json.loads((self._root / container / path).read_text(encoding="utf-8"))
        except FileNotFoundError as exc:
            raise ResourceNotFoundError("not found") from exc
