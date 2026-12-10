"""Azure Blob + Table storage access.

Blobs:   recipes/<recipe_id>.json        full recipe used by the app
         recipes-raw/<recipe_id>.json    original source text, so parsing can be rerun
Tables:  {prefix}recipes    PK="recipes"     RK=recipe_id    title, cuisine, source, licence
         {prefix}sessions   PK=user          RK=session_id   recipe, step, scale, timers
         {prefix}messages   PK=session_id    RK=<ns timestamp>-<rand>   (sorts chronologically)
"""

from __future__ import annotations

import json
import re
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from azure.core.exceptions import ResourceExistsError, ResourceNotFoundError
from azure.data.tables import TableServiceClient, UpdateMode
from azure.storage.blob import BlobServiceClient, ContentSettings

from .config import Settings
from .errors import NotFoundError, ValidationError

_ID_RE = re.compile(r"^[0-9a-f]{32}$")
_RECIPES_PK = "recipes"
_MAX_TABLE_STRING = 30_000  # Table Storage caps string properties at 32K UTF-16 chars


def new_id() -> str:
    return uuid.uuid4().hex


def check_id(value: Any, what: str = "id") -> str:
    """IDs end up in blob paths, table keys, and OData filters, so only accept our own format."""
    if not isinstance(value, str) or not _ID_RE.match(value):
        raise ValidationError(f"Invalid {what}.")
    return value


def now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def chunked(items: list[Any], size: int) -> Iterable[list[Any]]:
    for start in range(0, len(items), size):
        yield items[start : start + size]


class Store:
    def __init__(self, settings: Settings):
        self.settings = settings
        self._blobs = BlobServiceClient.from_connection_string(settings.storage_connection_string)
        self._tables = TableServiceClient.from_connection_string(settings.storage_connection_string)
        self.recipes = self._tables.get_table_client(settings.table_name("recipes"))
        self.sessions = self._tables.get_table_client(settings.table_name("sessions"))
        self.messages = self._tables.get_table_client(settings.table_name("messages"))

    def ensure_resources(self) -> None:
        for name in (self.settings.recipes_container, self.settings.raw_container):
            try:
                self._blobs.create_container(name)
            except ResourceExistsError:
                pass
        for kind in ("recipes", "sessions", "messages"):
            self._tables.create_table_if_not_exists(self.settings.table_name(kind))

    # ---------------------------------------------------------------- recipes

    def _put_json(self, container: str, path: str, data: dict[str, Any]) -> None:
        self._blobs.get_container_client(container).upload_blob(
            path,
            json.dumps(data, ensure_ascii=False).encode("utf-8"),
            overwrite=True,
            content_settings=ContentSettings(content_type="application/json"),
        )

    def save_recipe(self, recipe: dict[str, Any], raw: dict[str, Any]) -> None:
        recipe_id = check_id(recipe["id"], "recipe id")
        self._put_json(self.settings.raw_container, f"{recipe_id}.json", raw)
        self._put_json(self.settings.recipes_container, f"{recipe_id}.json", recipe)
        self.recipes.upsert_entity(
            {
                "PartitionKey": _RECIPES_PK,
                "RowKey": recipe_id,
                "title": recipe["title"],
                "cuisine": recipe.get("cuisine") or "",
                "source_url": recipe["source_url"],
                "author": recipe["author"],
                "licence": recipe["licence"],
                "updated_at": now_iso(),
            },
            mode=UpdateMode.REPLACE,
        )

    def _get_json(self, container: str, path: str) -> dict[str, Any]:
        return json.loads(self._blobs.get_container_client(container).download_blob(path).readall())

    def get_recipe(self, recipe_id: str) -> dict[str, Any]:
        check_id(recipe_id, "recipe id")
        try:
            return self._get_json(self.settings.recipes_container, f"{recipe_id}.json")
        except ResourceNotFoundError as exc:
            raise NotFoundError("Recipe not found.") from exc

    # --------------------------------------------------------------- sessions

    def create_session(self, user: str, fields: dict[str, Any]) -> dict[str, Any]:
        entity = {"PartitionKey": user, "RowKey": new_id(), "created_at": now_iso(), "updated_at": now_iso(),
                  **_pack(fields)}
        self.sessions.create_entity(entity)
        return _unpack(entity)

    def get_session(self, user: str, session_id: str) -> dict[str, Any]:
        check_id(session_id, "session id")
        try:
            return _unpack(self.sessions.get_entity(user, session_id))
        except ResourceNotFoundError as exc:
            raise NotFoundError("Session not found.") from exc

    def update_session(self, user: str, session_id: str, fields: dict[str, Any]) -> dict[str, Any]:
        self.get_session(user, session_id)
        self.sessions.update_entity(
            {"PartitionKey": user, "RowKey": session_id, "updated_at": now_iso(), **_pack(fields)},
            mode=UpdateMode.MERGE,
        )
        return self.get_session(user, session_id)

    # --------------------------------------------------------------- messages

    def add_message(self, session_id: str, role: str, content: str, results: list[dict[str, Any]] | None = None,
                    tools: list[dict[str, Any]] | None = None) -> None:
        self.messages.create_entity(
            {
                "PartitionKey": session_id,
                "RowKey": f"{time.time_ns():020d}-{uuid.uuid4().hex[:6]}",
                "role": role,
                "content": content[:_MAX_TABLE_STRING],
                "results": json.dumps(results or []),
                "tools": json.dumps(tools or []),
                "created_at": now_iso(),
            }
        )

    def list_messages(self, session_id: str) -> list[dict[str, Any]]:
        rows = self.messages.query_entities("PartitionKey eq @pk", parameters={"pk": session_id})
        return [
            {"id": r["RowKey"], "role": r["role"], "content": r["content"], "results": json.loads(r.get("results") or "[]"),
             "tools": json.loads(r.get("tools") or "[]")}
            for r in sorted(rows, key=lambda r: r["RowKey"])
        ]


def _pack(fields: dict[str, Any]) -> dict[str, Any]:
    return {k: json.dumps(v) if isinstance(v, (list, dict)) else v for k, v in fields.items()}


def _unpack(entity: dict[str, Any]) -> dict[str, Any]:
    out = {k: v for k, v in entity.items() if k not in ("PartitionKey", "RowKey")}
    out["timers"] = json.loads(out.get("timers") or "[]")
    out["id"] = entity["RowKey"]
    return out
