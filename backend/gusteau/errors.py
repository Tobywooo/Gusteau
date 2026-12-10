"""Exception types the HTTP layer maps to status codes."""


class GusteauError(Exception):
    """Base class. The message is safe to show to the user."""

    status_code = 500


class ConfigError(GusteauError):
    status_code = 500


class ValidationError(GusteauError):
    status_code = 400


class NotFoundError(GusteauError):
    status_code = 404


class ModelAPIError(GusteauError):
    """The LLM or embedding API failed or returned something unusable."""

    status_code = 502


class SearchIndexError(GusteauError):
    status_code = 502
