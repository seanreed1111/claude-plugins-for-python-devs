"""Receipts and how long ago they were issued."""

from dataclasses import dataclass, field
from datetime import UTC, datetime


@dataclass
class Receipt:
    total: str
    issued_at: datetime = field(default_factory=lambda: datetime.now(UTC))

    def age_seconds(self) -> int:
        """Whole seconds since the receipt was issued."""
        return int((datetime.now(UTC) - self.issued_at).total_seconds())
