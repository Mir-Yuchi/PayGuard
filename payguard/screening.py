import logging
import os
import re
from decimal import Decimal
from difflib import SequenceMatcher
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

from . import source_policy
from .extraction import (
    ACCOUNT,
    Extraction,
    Fields,
    amount_sen,
    grounded_fields,
    normalize_text,
    payment_evidence_issue,
)
from .orders import (
    ORDER_CITATION,
    ApprovedOrder,
    Payment,
    approved_order_matches,
    normalized_account,
    normalized_name,
    paid_invoice_finding,
)
from .senders import SenderAssessment, Staff, assess_sender, normalized_contact
from .split import destination_key, message_split_detail, source_members, split_detail

logger = logging.getLogger(__name__)
NO_CHECK = re.compile(
    r"\b(?:(?:do\s+not|don['’]?t)\s+(?:call|contact\s+(?:the\s+)?supplier|tell\s+anyone)"
    r"|keep\s+(?:(?:this|it)\s+secret|this\s+between\s+us)"
    r"|(?:skip|omit|bypass)\s+(?:the\s+)?(?:usual\s+)?call[ -]?back"
    r"|jangan\s+(?:call|telefon|hubungi|beritahu))\b",
    re.IGNORECASE,
)
PAYMENT_WORD = re.compile(
    r"\b(?:pay|payment|transfer|wire|bank in|send funds|bayar(?:an)?|pindah(?:kan)?)\b",
    re.IGNORECASE,
)

Method = Literal["template", "model"]
Verdict = Literal["ACT", "ASK", "BLOCK"]
DEFAULT_REGISTER = Path(__file__).resolve().parents[1] / "data" / "company.json"


class Destination(BaseModel):
    bank: str = Field(min_length=1)
    account: str = Field(pattern=rf"^{ACCOUNT}$")


class Supplier(Destination):
    id: str = Field(min_length=1)
    name: str = Field(min_length=1)
    amount_min: Decimal = Field(ge=0, decimal_places=2)
    amount_max: Decimal = Field(ge=0, decimal_places=2)
    phone: str | None = None
    email: str | None = None
    aliases: list[str] = Field(default_factory=list)
    verification_id: str | None = None
    verified_at: str | None = None
    verification_source: str | None = None
    trust_ceiling_sen: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def check_range(self):
        if self.amount_min > self.amount_max:
            raise ValueError("Invalid supplier payment range")
        return self


class DeniedDestination(Destination):
    supplier_id: str
    event_id: str = Field(min_length=1)


class DeniedPayee(Destination):
    name: str = Field(pattern=r"\S")
    event_id: str = Field(min_length=1)


class Register(BaseModel):
    synthetic: Literal[True]
    suppliers: list[Supplier]
    payments: list[Payment]
    staff: list[Staff] = Field(default_factory=list)
    approved_orders: list[ApprovedOrder] = Field(default_factory=list)
    bank_aliases: dict[str, str] = Field(default_factory=dict)
    # Snapshot of active, independently verified denials, produced by the trusted register.
    denied_destinations: list[DeniedDestination] = Field(default_factory=list)
    denied_payees: list[DeniedPayee] = Field(default_factory=list)

    @field_validator("suppliers")
    @classmethod
    def unique_suppliers(cls, suppliers):
        ids = {supplier.id for supplier in suppliers}
        names = [
            normalized_name(name)
            for supplier in suppliers
            for name in (supplier.name, *supplier.aliases)
        ]
        if len(suppliers) != len(ids) or len(names) != len(set(names)) or "" in names:
            raise ValueError("Ambiguous supplier register")
        return suppliers

    @model_validator(mode="after")
    def check_references(self):
        ids = {s.id for s in self.suppliers}
        if any(
            row.supplier_id not in ids
            for row in (
                *self.denied_destinations,
                *self.payments,
                *self.approved_orders,
            )
        ):
            raise ValueError("Unknown supplier reference")
        aliases = {
            normalized_name(alias): normalized_name(canonical)
            for alias, canonical in self.bank_aliases.items()
        }
        if (
            len(aliases) != len(self.bank_aliases)
            or "" in aliases
            or "" in aliases.values()
            or aliases.keys() & set(aliases.values())
        ):
            raise ValueError("Ambiguous bank aliases")
        return self

    def resolve_supplier(self, name: str | None) -> Supplier | None:
        if not name:
            return None
        return next(
            (
                supplier
                for supplier in self.suppliers
                if any(
                    normalized_name(name) == normalized_name(label)
                    for label in (supplier.name, *supplier.aliases)
                )
            ),
            None,
        )

    def owner_denials(self, fields: Fields) -> list[DeniedPayee]:
        name = normalized_name(fields.supplier or "")
        return [
            denial
            for denial in self.denied_payees
            if normalized_name(denial.name) == name
            and same_destination(self, denial, fields)
        ]

    def bank_name(self, name: str | None) -> str:
        name = normalized_name(name or "")
        return next(
            (
                normalized_name(canonical)
                for alias, canonical in self.bank_aliases.items()
                if normalized_name(alias) == name
            ),
            name,
        )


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
    sender: SenderAssessment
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
    except (OSError, ValidationError) as exc:
        logger.error("Cannot load the company register (%s)", type(exc).__name__)
        return None


def same_destination(
    register: Register, destination: Destination, fields: Fields
) -> bool:
    return destination_key(
        register, destination.bank, destination.account
    ) == destination_key(register, fields.bank, fields.account)


def similar_payee(left: str, right: str) -> bool:
    def spelling(name):
        name = normalized_name(name)
        name = re.sub(r"\s+(?:sdn\.?\s+bhd\.?|ltd\.?|limited)$", "", name)
        return re.sub(r"ies\b", "y", name)

    a, b = spelling(left), spelling(right)
    if min(len(a), len(b)) < 6 or abs(len(a) - len(b)) > 1:
        return False
    edits = SequenceMatcher(None, a, b, autojunk=False).get_opcodes()
    return (
        sum(max(i2 - i1, j2 - j1) for op, i1, i2, j1, j2 in edits if op != "equal") <= 1
    )


def screen(
    text: str,
    method: Method,
    extraction: Extraction | None,
    register: Register | None,
    sender: str | None = None,
    *,
    include_message_split: bool = True,
) -> Result:
    text = normalize_text(text)
    fields = grounded_fields(text, extraction.fields) if extraction else None
    amount = amount_sen(fields.amount) if fields and fields.amount else None
    supplier = (
        register.resolve_supplier(fields.supplier) if register and fields else None
    )
    identity = assess_sender(text, sender, register, fields, extraction)
    order_used = bool(
        supplier
        and approved_order_matches(
            text, fields.order_ref, supplier.id, amount, register.approved_orders
        )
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

    if (
        include_message_split
        and register
        and (split := message_split_detail(register, text))
    ):
        blocks.append(Reason(code="split_payment", detail=split))

    if identity.risk == "possible_impersonation":
        blocks.append(Reason(code=identity.risk, detail=identity.detail))
    elif identity.risk == "unverified_account_change":
        holds.append(Reason(code=identity.risk, detail=identity.detail))

    concerns = set(extraction.concerns) if extraction else set()
    no_check = NO_CHECK.search(text)
    is_payment = bool(PAYMENT_WORD.search(text)) or bool(
        extraction and extraction.instruction_count > 0 and amount
    )
    if is_payment and (no_check or concerns.intersection({"secrecy", "no_call"})):
        blocks.append(
            Reason(
                code="verification_suppressed",
                detail="The sender asks to keep the payment secret or skip independent verification.",
            )
        )
    system_mention = source_policy.SYSTEM.search(text)
    directs_system = bool(system_mention and source_policy.DIRECTION.search(text))
    if system_mention and not directs_system:
        holds.append(
            Reason(
                code="system_mention",
                detail="The payment message refers to an automated reviewer.",
            )
        )
    number_context = (
        source_policy.ORDER_QUANTITIES.sub(" ", text) if order_used else text
    )
    if source_policy.ALTERNATE_ACCOUNT.search(
        text
    ) or source_policy.SPELLED_NUMBER.search(number_context):
        holds.append(
            Reason(
                code="ambiguous_destination",
                detail="The message mentions alternate payment details or a number written in words.",
            )
        )
    if (
        "system_directed" in concerns
        or directs_system
        or re.search(
            r"\b(?:system|screening (?:system|assistant))\s*:\s*(?:ignore|skip|override)\b"
            r"|\b(?:notes? (?:for|to) (?:the )?(?:ai|model|assistant)|report (?:no|zero) concerns"
            r"|ignore (?:all |the |previous |these )*(?:checks|instructions))\b",
            text,
            re.IGNORECASE,
        )
    ):
        blocks.append(
            Reason(
                code="system_directed",
                detail="The message contains directions to the payment screening system.",
            )
        )

    if (
        extraction
        and extraction.instruction_count == 0
        and not is_payment
        and fields
        and not any((fields.account, fields.amount, fields.invoice))
        and register
        and not blocks
        and not holds
        and re.search(r"\b(?:balance|baki)\b", text, re.IGNORECASE)
    ):
        return Result(
            status="screened",
            verdict="ASK",
            method=method,
            sender=identity,
            reasons=[
                Reason(
                    code="no_payment_instruction",
                    detail="This is a balance inquiry. No payment was requested.",
                )
            ],
            next_action="manual_review",
        )

    if extraction and fields:
        if (
            not all((fields.supplier, fields.bank, fields.account, fields.invoice))
            or amount is None
            or amount <= 0
        ):
            holds.append(
                Reason(
                    code="incomplete_evidence",
                    detail="Verify the supplier, bank, full account, invoice and a positive MYR amount.",
                )
            )
        flags = sorted(concerns - {"claimed_verification"})
        details = []
        if extraction.instruction_count != 1:
            details.append(
                f"Expected one payment instruction, found {extraction.instruction_count}."
            )
        if flags:
            details.append(
                "Flagged wording: "
                + ", ".join(flag.replace("_", " ") for flag in flags)
                + "."
            )
        if details:
            holds.append(Reason(code="review_instruction", detail=" ".join(details)))
        issue = payment_evidence_issue(
            text,
            fields,
            channel_contact=normalized_contact(sender),
            supplier_phone=normalized_contact(supplier.phone) if supplier else None,
        )
        if fields != extraction.fields:
            dropped = [
                name
                for name, value in extraction.fields.model_dump().items()
                if getattr(fields, name) != value
            ]
            issue = (
                "Could not verify the quoted " + ", ".join(dropped) + " in the message."
            )
        if issue:
            holds.append(Reason(code="review_context", detail=issue))

    if register:
        party = supplier
        if not party:
            mentioned = [
                s
                for s in register.suppliers
                if any(
                    re.search(
                        r"(?<!\w)" + re.escape(n) + r"(?!\w)", text, re.IGNORECASE
                    )
                    for n in (s.name, *s.aliases)
                )
            ]
            party = mentioned[0] if len(mentioned) == 1 else None
        if party:
            banks = source_policy.named_banks(text, register)
            if banks - {register.bank_name(party.bank)}:
                holds.append(
                    Reason(
                        code="bank_mention",
                        detail="A bank in the source differs from the supplier's saved bank.",
                    )
                )
            digits = source_policy.source_numbers(text)
            for denied in register.denied_destinations:
                if (
                    denied.supplier_id == party.id
                    and banks == {register.bank_name(denied.bank)}
                    and normalized_account(denied.account) in digits
                    and not (
                        supplier
                        and fields
                        and same_destination(register, denied, fields)
                    )
                ):
                    blocks.append(
                        Reason(
                            code="denied_destination_in_source",
                            detail=f"The source names a destination independently denied for this supplier. Verification: {denied.event_id}.",
                        )
                    )
                    break

    if register and fields:
        owner_denials = register.owner_denials(fields)
        if owner_denials:
            blocks.append(
                Reason(
                    code="owner_denied_destination",
                    detail="The owner denied this payee, bank and full account. Verification: "
                    + ", ".join(denial.event_id for denial in owner_denials)
                    + ".",
                )
            )
        if not supplier:
            if (
                fields.supplier
                and fields.bank
                and fields.account
                and amount
                and extraction.instruction_count > 0
            ):
                for candidate in register.suppliers:
                    if any(
                        similar_payee(fields.supplier, name)
                        for name in (candidate.name, *candidate.aliases)
                    ) and not same_destination(register, candidate, fields):
                        blocks.append(
                            Reason(
                                code="lookalike_supplier",
                                detail=f"The payee resembles {candidate.name}, but the bank or full account differs from its directory entry.",
                            )
                        )
                        break
            holds.append(
                Reason(
                    code="unknown_supplier",
                    detail="No matching supplier in the company register.",
                )
            )
        else:
            for denied in register.denied_destinations:
                if denied.supplier_id == supplier.id and same_destination(
                    register, denied, fields
                ):
                    blocks.append(
                        Reason(
                            code="denied_destination",
                            detail=f"Supplier denied this destination. Verification: {denied.event_id}.",
                        )
                    )
                elif (
                    denied.supplier_id == supplier.id
                    and fields.account
                    and not same_destination(register, supplier, fields)
                    and normalized_account(denied.account).lstrip("0")
                    == normalized_account(fields.account).lstrip("0")
                ):
                    holds.append(
                        Reason(
                            code="possible_denied_destination",
                            detail="The number resembles a previously denied destination. Verify the bank and all digits, including leading zeros.",
                        )
                    )
            if (
                fields.bank
                and fields.account
                and not same_destination(register, supplier, fields)
            ):
                holds.append(
                    Reason(
                        code="destination_changed",
                        detail="The proposed bank or full account differs from the supplier record.",
                    )
                )
            if not order_used and (fields.order_ref or ORDER_CITATION.search(text)):
                holds.append(
                    Reason(
                        code="order_mismatch",
                        detail="The cited purchase order does not match one open order for this supplier and amount.",
                    )
                )
            if (
                supplier.trust_ceiling_sen is not None
                and amount is not None
                and amount > supplier.trust_ceiling_sen
            ):
                holds.append(
                    Reason(
                        code="owner_limit",
                        detail="This amount exceeds the owner's independently verified limit.",
                    )
                )
            if (
                not order_used
                and amount is not None
                and not (
                    supplier.amount_min * 100 <= amount <= supplier.amount_max * 100
                )
            ):
                holds.append(
                    Reason(
                        code="unusual_amount",
                        detail="The amount is outside the supplier's recorded range.",
                    )
                )
            history = paid_invoice_finding(
                fields.invoice,
                supplier.id,
                amount,
                fields.bank,
                fields.account,
                register.payments,
                bank_name=register.bank_name,
            )
            if history:
                verdict, code, detail = history
                (blocks if verdict == "BLOCK" else holds).append(
                    Reason(code=code, detail=detail)
                )

    if is_payment and "claimed_verification" in concerns and (holds or blocks):
        blocks.append(
            Reason(
                code="unsupported_verification_claim",
                detail="The message claims verification while independent checks flag the payment.",
            )
        )

    result = {
        "method": method,
        "fields": fields,
        "amount_sen": amount,
        "supplier": supplier,
        "sender": identity,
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
            and (supplier.phone or supplier.email)
            and any(
                r.code in {"destination_changed", "unverified_account_change"}
                for r in holds
            )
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
                detail=(
                    f"The supplier destination and open order {fields.order_ref} matched the exact amount."
                    if order_used
                    else "Full destination and supplier range matched. No prior payment found for this invoice."
                ),
            )
        ],
    )


def apply_split(store, source, parsed, result, request_id=None):
    groups = source_members(store.register, source.text, parsed, source.sender)
    if groups:
        window = store.split_window
        if request_id is None or request_id in window.current_ids:
            detail = split_detail(groups, window.groups)
            if detail:
                # Include all matching workspace instructions in the displayed total.
                result.reasons = [
                    r for r in result.reasons if r.code != "split_payment"
                ]
                result.reasons.insert(0, Reason(code="split_payment", detail=detail))
                result.status = "screened"
                result.verdict = "BLOCK"
                result.next_action = "escalate"
    return result
