"""Every error the app raises on purpose: a stable code, whether a retry can help, and what to do."""

from dataclasses import KW_ONLY, dataclass
from enum import StrEnum
from typing import Any


class Category(StrEnum):
    CONFIG = "config"
    DATA = "data"
    SOURCE = "source"
    PROVIDER = "provider"
    PERSISTENCE = "persistence"
    INTERNAL = "internal"


@dataclass(frozen=True)
class ErrorSpec:
    category: Category
    _: KW_ONLY  # retryable and remediation are named at every use: ErrorSpec(cat, retryable=True, ...)
    retryable: bool
    remediation: str  # a template; filled from the error's context


class Code(StrEnum):
    CONFIG_MISSING_KEY = "CONFIG_MISSING_KEY"
    CONFIG_BAD_ADAPTER = "CONFIG_BAD_ADAPTER"
    SOURCE_FETCH_FAILED = "SOURCE_FETCH_FAILED"
    STORE_WRITE_FAILED = "STORE_WRITE_FAILED"


CATALOG: dict[Code, ErrorSpec] = {
    Code.CONFIG_MISSING_KEY: ErrorSpec(
        Category.CONFIG,
        retryable=False,
        remediation="Set {key} in {file} or as env var {env_var}.",
    ),
    Code.CONFIG_BAD_ADAPTER: ErrorSpec(
        Category.CONFIG,
        retryable=False,
        remediation="Set {key} to a known adapter name; got {value!r}.",
    ),
    Code.SOURCE_FETCH_FAILED: ErrorSpec(
        Category.SOURCE,
        retryable=True,
        remediation="Check that {url} is reachable; the item was skipped.",
    ),
    Code.STORE_WRITE_FAILED: ErrorSpec(
        Category.PERSISTENCE,
        retryable=True,
        remediation="Check that {path} is writable and not locked.",
    ),
}


class AppError(Exception):
    def __init__(self, code: Code, message: str, **context: Any) -> None:
        super().__init__(message)
        spec = CATALOG[code]
        self.code = code
        self.category = spec.category
        self.retryable = spec.retryable
        self.remediation = spec.remediation.format_map(_Missing(context))
        self.context = context

    def as_log_fields(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code.value,
                "category": self.category.value,
                "retryable": self.retryable,
                "remediation": self.remediation,
                "message": str(self),
                **self.context,
            }
        }


class _Missing(dict[str, Any]):
    def __missing__(self, key: str) -> str:
        return f"<{key}?>"
