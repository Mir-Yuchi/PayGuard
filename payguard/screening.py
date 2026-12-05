import os
import re
from decimal import Decimal
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from .extraction import (
    ACCOUNT,
    Extraction,
    Fields,
    amount_sen,
    grounded_fields,
    standard_model_instruction,
)

Method = Literal["template", "model"]
Verdict = Literal["ACT", "ASK", "BLOCK"]
DEFAULT_REGISTER = Path(__file__).resolve().parents[1] / "data" / "company.json"


def normalized_account(value: str) -> str:
    return re.sub(r"[ -]", "", value)


def normalized_name(value: str) -> str:
    return " ".join(value.casefold().split())


class Destination(BaseModel):
    bank: str = Field(min_length=1)
    account: str = Field(pattern=rf"^{ACCOUNT}$")


class Supplier(Destination):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    amount_min: Decimal = Field(ge=0, decimal_places=2)
    amount_max: Decimal = Field(ge=0, decimal_places=2)
    phone: str | None

    @model_validator(mode="after")
    def check_range(self):
        if self.amount_min > self.amount_max:
            raise ValueError("Invalid supplier payment range")
        return self


class DeniedDestination(Destination):
    supplier_id: str
    event_id: str = Field(min_length=1)


class Payment(BaseModel):
    supplier_id: str
    invoice_no: str = Field(min_length=1)


class Register(BaseModel):
    synthetic: Literal[True]
    suppliers: list[Supplier]
    payments: list[Payment]
    # Snapshot of active, independently verified denials, produced by the trusted register.
    denied_destinations: list[DeniedDestination] = Field(default_factory=list)

    @field_validator("suppliers")
    @classmethod
    def unique_suppliers(cls, suppliers):
        ids = {supplier.id for supplier in suppliers}
        names = {normalized_name(supplier.name) for supplier in suppliers}
        if len(suppliers) != len(ids) or len(suppliers) != len(names):
            raise ValueError("Ambiguous supplier register")
        return suppliers

    @model_validator(mode="after")
    def check_references(self):
        ids = {s.id for s in self.suppliers}
        if any(
            row.supplier_id not in ids
            for row in (*self.denied_destinations, *self.payments)
        ):
            raise ValueError("Unknown supplier reference")
        return self


class Reason(BaseModel):
    code: str
    detail: str


class Result(BaseModel):
    status: Literal["screened", "unverified"]
    verdict: Verdict | None
    method: Method
    fields: Fields | None = None
    amount_sen: int | None = None
    supplier: Supplier | None = None
    reasons: list[Reason]
    next_action: Literal[
        "review_for_approval",
        "verify_destination",
        "manual_review",
        "escalate",
        "retry",
    ]


def read_register() -> Register | None:
    try:
        path = Path(os.environ.get("PAYGUARD_REGISTER", DEFAULT_REGISTER))
        return Register.model_validate_json(path.read_bytes())
    except (OSError, ValidationError):
        return None


def same_destination(destination: Destination, fields: Fields) -> bool:
    return normalized_name(destination.bank) == normalized_name(
        fields.bank or ""
    ) and normalized_account(destination.account) == normalized_account(
        fields.account or ""
    )


def screen(
    text: str, method: Method, extraction: Extraction | None, register: Register | None
) -> Result:
    fields = grounded_fields(text, extraction.fields) if extraction else None
    amount = amount_sen(fields.amount) if fields and fields.amount else None
    supplier = (
        next(
            (
                s
                for s in register.suppliers
                if fields
                and fields.supplier
                and normalized_name(s.name) == normalized_name(fields.supplier)
            ),
            None,
        )
        if register
        else None
    )
    blocks: list[Reason] = []
    holds: list[Reason] = []
    missing = []
    if not extraction:
        missing.append(
            Reason(
                code="extraction_unavailable",
                detail="A verified extraction is unavailable. Retry screening.",
            )
        )
    if not register:
        missing.append(
            Reason(
                code="register_unavailable",
                detail="The company register is unavailable or invalid.",
            )
        )

    no_check = re.search(
        r"\b(?:do not call|don't call|don’t call|do not tell anyone|keep (?:this|it) secret)\b",
        text,
        re.IGNORECASE,
    )
    if no_check and re.search(
        r"\b(?:pay|payment|transfer|wire|send funds)\b", text, re.IGNORECASE
    ):
        blocks.append(Reason(code="verification_suppressed", detail=no_check.group()))

    if extraction and fields:
        if not all(fields.model_dump().values()) or amount is None or amount <= 0:
            holds.append(
                Reason(
                    code="incomplete_evidence",
                    detail="Verify all five payment fields and a positive MYR amount.",
                )
            )
        if extraction.instruction_count != 1 or extraction.concerns:
            holds.append(
                Reason(
                    code="review_instruction",
                    detail="Verify the instruction count and flagged wording.",
                )
            )
        if method == "model" and not standard_model_instruction(text, fields):
            holds.append(
                Reason(
                    code="review_context",
                    detail="Review the full instruction before approval.",
                )
            )

    if register and fields:
        if not supplier:
            holds.append(
                Reason(
                    code="unknown_supplier",
                    detail="No matching supplier in the company register.",
                )
            )
        else:
            for denied in register.denied_destinations:
                if denied.supplier_id == supplier.id and same_destination(
                    denied, fields
                ):
                    blocks.append(
                        Reason(
                            code="denied_destination",
                            detail=f"Supplier denied this destination. Verification: {denied.event_id}.",
                        )
                    )
            if (
                fields.bank
                and fields.account
                and not same_destination(supplier, fields)
            ):
                holds.append(
                    Reason(
                        code="destination_changed",
                        detail="The proposed bank or full account differs from the supplier record.",
                    )
                )
            if amount is not None and not (
                supplier.amount_min * 100 <= amount <= supplier.amount_max * 100
            ):
                holds.append(
                    Reason(
                        code="unusual_amount",
                        detail="The amount is outside the supplier's recorded range.",
                    )
                )
            if fields.invoice:
                paid = {
                    p.invoice_no.casefold()
                    for p in register.payments
                    if p.supplier_id == supplier.id
                }
                invoice = fields.invoice.casefold()
                if invoice in paid:
                    holds.append(
                        Reason(
                            code="paid_invoice",
                            detail="The register already records payment for this supplier invoice.",
                        )
                    )
                elif any(
                    invoice.replace("-", "") == previous.replace("-", "")
                    for previous in paid
                ):
                    holds.append(
                        Reason(
                            code="possible_paid_invoice",
                            detail="A paid invoice for this supplier differs only in hyphenation. Verify the original.",
                        )
                    )

    result = {
        "method": method,
        "fields": fields,
        "amount_sen": amount,
        "supplier": supplier,
    }
    if blocks:
        return Result(
            **result,
            status="screened",
            verdict="BLOCK",
            next_action="escalate",
            reasons=blocks + holds + missing,
        )
    if missing:
        return Result(
            **result,
            status="unverified",
            verdict=None,
            next_action="retry",
            reasons=missing + holds,
        )
    if holds:
        callback = (
            supplier
            and supplier.phone
            and any(r.code == "destination_changed" for r in holds)
        )
        return Result(
            **result,
            status="screened",
            verdict="ASK",
            next_action="verify_destination" if callback else "manual_review",
            reasons=holds,
        )
    return Result(
        **result,
        status="screened",
        verdict="ACT",
        next_action="review_for_approval",
        reasons=[
            Reason(
                code="checks_passed",
                detail="Full destination and supplier range matched. No prior payment found for this invoice.",
            )
        ],
    )
