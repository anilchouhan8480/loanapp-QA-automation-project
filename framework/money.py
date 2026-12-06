"""Money helpers. Tests compare money as Decimal, never as float."""

from __future__ import annotations

from decimal import Decimal


def parse_inr(text: str) -> Decimal:
    """'₹3,00,000.00' or '₹11,505.08 per month' -> Decimal('300000.00') / Decimal('11505.08')."""
    cleaned = text.replace("₹", "").replace(",", "").replace("per month", "").strip()
    return Decimal(cleaned)


def to_decimal(value: float | int | str) -> Decimal:
    """JSON numbers arrive as float; str() keeps the exact decimal text the server sent (11505.08)."""
    return Decimal(str(value))


def paise_to_rupees(paise: int) -> Decimal:
    return (Decimal(paise) / 100).quantize(Decimal("0.01"))


def format_inr(amount: Decimal) -> str:
    """Decimal('300000.5') -> '₹3,00,000.50', the way the UI shows money (Indian digit grouping)."""
    rupees, paise = f"{amount:.2f}".split(".")
    head, tail = rupees[:-3], rupees[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "₹" + ",".join(([head] if head else []) + groups + [tail]) + f".{paise}"
