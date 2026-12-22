"""Parse money amounts typed by a user."""

from decimal import Decimal, InvalidOperation


class AmountError(ValueError):
    """An amount the shop can't accept. `raw` is the text that was given."""

    def __init__(self, raw: str, reason: str) -> None:
        super().__init__(f"bad amount {raw!r}: {reason}")
        self.raw = raw
        self.reason = reason


def parse_amount(raw: str) -> Decimal:
    """Turn "12.50" or "$12.50" into Decimal("12.50"), rounded to cents.

    Raises AmountError for text that isn't a number and for negative amounts.
    """
    text = raw.strip().removeprefix("$")
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise AmountError(raw, "not a number") from exc
    if value < 0:
        raise AmountError(raw, "negative")
    return value.quantize(Decimal("0.01"))
