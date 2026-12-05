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
    return re.sub(r"[ .-]", "", value)


def normalized_name(value: str) -> str:
    return " ".join(value.casefold().split())


ORDER_CITATION = re.compile(
    r"\b(?:po(?:-(?=[\w-]*[0-9])|[0-9])|(?:purchase\s+order|po)\s*(?:no\.?\s*)?[:#]\s*\w"
    r"|(?:purchase\s+order|po)\s+(?:no\.?\s+)?"
    r"(?=[\w-]*[0-9])[\w-]+)",
    re.IGNORECASE,
)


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
    compact = re.sub(r"[\W_]", "", ref)
    formatting_matches = [
        row
        for row in supplier_payments
        if compact and re.sub(r"[\W_]", "", row.invoice_no.casefold()) == compact
    ]
    # A unique formatted reference can corroborate altered payment details.
    # Several distinct paid IDs with that spelling need reconciliation first.
    groups = re.findall(r"[a-z]+|[0-9]+", ref)
    candidates = exact or [
        row
        for row in formatting_matches
        if re.findall(r"[a-z]+|[0-9]+", row.invoice_no.casefold()) == groups
    ]
    if not exact and len({row.invoice_no.casefold() for row in formatting_matches}) > 1:
        candidates = []
    for row in candidates:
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
    serial = invoice_serial_key(invoice)
    if formatting_matches or any(
        invoice_serial_key(row.invoice_no) == serial for row in supplier_payments
    ):
        return (
            "ASK",
            "possible_paid_invoice",
            "The reference resembles a paid invoice for this supplier. Verify the original.",
        )
    return None


def invoice_serial_key(reference: str) -> str:
    compact = re.sub(r"[\W_]", "", reference.casefold())

    def serial(match):
        digits = match.group().replace("o", "0")
        return digits.lstrip("0") or "0"

    # Only the numeric suffix can contain padding or an OCR zero. Keep the
    # supplier's alphabetic prefix intact and reserve this comparison for ASK.
    return re.sub(r"[0-9][0-9o]*$", serial, compact)
