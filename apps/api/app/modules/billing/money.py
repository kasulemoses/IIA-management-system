"""Decimal helpers. Never use floats for money."""

from decimal import ROUND_HALF_UP, Decimal

CENT = Decimal("0.01")
ZERO = Decimal("0.00")


def q(value: Decimal | int | str) -> Decimal:
    """Round to 2 decimal places, half up (the usual commercial rounding)."""
    return Decimal(value).quantize(CENT, rounding=ROUND_HALF_UP)


def line_amounts(
    quantity: Decimal, unit_price: Decimal, tax_rate: Decimal
) -> tuple[Decimal, Decimal, Decimal]:
    """(subtotal, tax, total) for an invoice line."""
    subtotal = q(quantity * unit_price)
    tax = q(subtotal * tax_rate / Decimal(100))
    return subtotal, tax, subtotal + tax


def format_amount(amount: Decimal, currency: str = "UGX") -> str:
    """'UGX 1,500,000' (no decimals shown when the amount is whole)."""
    if amount == amount.to_integral_value():
        return f"{currency} {amount:,.0f}"
    return f"{currency} {amount:,.2f}"
