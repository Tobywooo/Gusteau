"""Azure AI Search index: one document per recipe, with filters and the same retrieval modes as folio_ai."""

from __future__ import annotations

from typing import Any

from azure.core.credentials import AzureKeyCredential
from azure.core.exceptions import HttpResponseError, ResourceNotFoundError
from azure.search.documents import SearchClient
from azure.search.documents.indexes import SearchIndexClient
from azure.search.documents.indexes.models import (
    HnswAlgorithmConfiguration,
    SearchableField,
    SearchField,
    SearchFieldDataType,
    SearchIndex,
    SemanticConfiguration,
    SemanticField,
    SemanticPrioritizedFields,
    SemanticSearch,
    SimpleField,
    VectorSearch,
    VectorSearchProfile,
)
from azure.search.documents.models import VectorizedQuery

from .config import Settings
from .errors import SearchIndexError
from .storage import chunked

SEMANTIC_CONFIG = "default"
_PROFILE = "default-profile"
_HNSW = "default-hnsw"
_FIELDS = ["id", "title", "summary", "cuisine", "course", "total_minutes", "servings", "step_count", "image_url"]


def _quote(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def build_filter(cuisine: str | None = None, course: str | None = None, max_minutes: int | None = None) -> str | None:
    parts = []
    if cuisine:
        parts.append(f"cuisine eq {_quote(cuisine)}")
    if course:
        parts.append(f"course eq {_quote(course)}")
    if max_minutes:
        parts.append(f"total_minutes le {int(max_minutes)}")  # recipes with no listed time are excluded
    return " and ".join(parts) or None


class RecipeIndex:
    def __init__(self, settings: Settings):
        self.settings = settings
        credential = AzureKeyCredential(settings.search_api_key)
        self._index_client = SearchIndexClient(settings.search_endpoint, credential)
        self._client = SearchClient(settings.search_endpoint, settings.search_index_name, credential)

    def build_index(self) -> SearchIndex:
        text = SearchFieldDataType.String
        number = SearchFieldDataType.Int32
        return SearchIndex(
            name=self.settings.search_index_name,
            fields=[
                SimpleField(name="id", type=text, key=True, filterable=True),
                SearchableField(name="title", type=text, analyzer_name="en.microsoft", sortable=True),
                SearchableField(name="summary", type=text, analyzer_name="en.microsoft"),
                SearchableField(name="ingredients", type=text, analyzer_name="en.microsoft"),
                SimpleField(name="cuisine", type=text, filterable=True, facetable=True),
                SimpleField(name="course", type=text, filterable=True, facetable=True),
                SimpleField(name="total_minutes", type=number, filterable=True, sortable=True),
                SimpleField(name="servings", type=number),
                SimpleField(name="step_count", type=number),
                SimpleField(name="image_url", type=text, filterable=True),
                SimpleField(name="featured", type=number, filterable=True, sortable=True),
                SearchField(
                    name="content_vector",
                    type=SearchFieldDataType.Collection(SearchFieldDataType.Single),
                    searchable=True,
                    vector_search_dimensions=self.settings.embedding_dimensions,
                    vector_search_profile_name=_PROFILE,
                ),
            ],
            vector_search=VectorSearch(
                algorithms=[HnswAlgorithmConfiguration(name=_HNSW)],
                profiles=[VectorSearchProfile(name=_PROFILE, algorithm_configuration_name=_HNSW)],
            ),
            semantic_search=SemanticSearch(
                configurations=[
                    SemanticConfiguration(
                        name=SEMANTIC_CONFIG,
                        prioritized_fields=SemanticPrioritizedFields(
                            title_field=SemanticField(field_name="title"),
                            content_fields=[SemanticField(field_name="summary"), SemanticField(field_name="ingredients")],
                        ),
                    )
                ]
            ),
        )

    def ensure_index(self) -> None:
        try:
            self._index_client.get_index(self.settings.search_index_name)
        except ResourceNotFoundError:
            self._index_client.create_index(self.build_index())

    def upload(self, documents: list[dict[str, Any]]) -> None:
        for batch in chunked(documents, 100):
            failed = [r for r in self._client.upload_documents(documents=batch) if not r.succeeded]
            if failed:
                raise SearchIndexError(f"Search rejected {len(failed)} recipe(s): {failed[0].error_message}")

    def search(self, query: str, query_vector: list[float] | None, mode: str, odata_filter: str | None, top: int,
               skip: int = 0) -> list[dict[str, Any]]:
        """Search recipes, or list them (best-documented first) when there is no query."""
        kwargs: dict[str, Any] = {"filter": odata_filter, "select": _FIELDS, "top": top, "skip": skip}
        if not query:
            kwargs["order_by"] = ["featured desc", "title asc"]
        elif query_vector is not None and mode != "keyword":
            kwargs["vector_queries"] = [
                VectorizedQuery(vector=query_vector, k_nearest_neighbors=max(top * 3, 30), fields="content_vector")
            ]
            if mode == "hybrid_semantic":
                kwargs["query_type"] = "semantic"
                kwargs["semantic_configuration_name"] = SEMANTIC_CONFIG
        if query and "query_type" not in kwargs:
            # Title matches matter most: "onion soup" should beat a soup that contains onion.
            kwargs["search_fields"] = ["title", "summary", "ingredients"]
        try:
            rows = self._client.search(search_text=None if query and mode == "vector" else (query or "*"), **kwargs)
            return [{field: r.get(field) for field in _FIELDS} for r in rows]
        except HttpResponseError as exc:
            raise SearchIndexError(f"Recipe search failed: {exc.message}") from exc

    def facets(self) -> dict[str, list[dict[str, Any]]]:
        try:
            result = self._client.search("*", facets=["cuisine,count:60", "course,count:40"], top=0)
            found = result.get_facets() or {}
        except HttpResponseError as exc:
            raise SearchIndexError(f"Recipe search failed: {exc.message}") from exc
        return {
            name: [{"value": f["value"], "count": f["count"]} for f in found.get(name, []) if f["value"]]
            for name in ("cuisine", "course")
        }
