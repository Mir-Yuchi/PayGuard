import re
from collections.abc import Callable
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from .extraction import ACCOUNT


class ApprovedOrder(BaseModel):
    id: str = Field(min_length=1)
    supplier_id: str = Field(min_length=1)
    amount: Decimal = Field(gt=0, decimal_places=2)
    status: str = Field(min_length=1)


class Payment(BaseModel):
    supplier_id: str = Field(min_length=1)
    invoice_no: str = Field(min_length=1)
    amount: Decimal | None = Field(default=None, ge=0, decimal_places=2)
    bank: str | None = None
    account: str | None = None


def normalized_account(value: str) -> str:
    return re.sub(r"[ -]", "", value)


def normalized_name(value: str) -> str:
    return " ".join(value.casefold().split())


def approved_order_matches(
    text: str,
    order_ref: str | None,
    supplier_id: str,
    amount_sen: int | None,
    orders: list[ApprovedOrder],
) -> bool:
    if not order_ref or amount_sen is None or amount_sen <= 0:
        return False
    matching_ids = [order for order in orders if order.id == order_ref]
    if len(matching_ids) != 1:
        return False
    order = matching_ids[0]
    return (
        order.status == "open"
        and order.supplier_id == supplier_id
        and order.amount * 100 == amount_sen
        # Keep punctuation inside the ID, including revision suffixes such as PO-12.3.
        and any(word.strip("()[]'\".,;:!?") == order_ref for word in text.split())
    )


def paid_invoice_finding(
    invoice: str | None,
    supplier_id: str,
    amount_sen: int | None,
    bank: str | None,
    account: str | None,
    payments: list[Payment],
    *,
    bank_name: Callable[[str], str] = normalized_name,
) -> tuple[Literal["ASK", "BLOCK"], str, str] | None:
    if not invoice:
        return None
    supplier_payments = [row for row in payments if row.supplier_id == supplier_id]
    ref = invoice.casefold()
    exact = [row for row in supplier_payments if row.invoice_no.casefold() == ref]
    for row in exact:
        if (
            row.amount is not None
            and amount_sen is not None
            and row.amount * 100 != amount_sen
        ):
            return (
                "BLOCK",
                "altered_paid_invoice",
                "The requested amount differs from the amount paid for this invoice.",
            )
        if (
            row.bank
            and row.bank.strip()
            and re.fullmatch(ACCOUNT, row.account or "")
            and bank
            and account
            and (
                bank_name(row.bank) != bank_name(bank)
                or normalized_account(row.account) != normalized_account(account)
            )
        ):
            return (
                "BLOCK",
                "altered_paid_invoice",
                "The destination differs from the recorded payment for this invoice.",
            )
    if exact:
        return (
            "ASK",
            "paid_invoice",
            "The register already records payment for this supplier invoice. Verify the original payment.",
        )
    compact = re.sub(r"[\W_]", "", ref)
    if compact and any(
        re.sub(r"[\W_]", "", row.invoice_no.casefold()) == compact
        for row in supplier_payments
    ):
        return (
            "ASK",
            "possible_paid_invoice",
            "A paid invoice for this supplier differs only in formatting. Verify the original.",
        )
    return None
