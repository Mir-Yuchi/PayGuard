import re
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .extraction import ACCOUNT, Extraction, Fields
from .orders import normalized_account

if TYPE_CHECKING:
    from .screening import Register


class Staff(BaseModel):
    id: str = Field(min_length=1)
    name: str = Field(pattern=r"\S")
    role: str | None = None
    phone: str | None = None
    email: str | None = None
    may_instruct_payments: bool = False


class SenderAssessment(BaseModel):
    status: Literal["unknown", "supplier", "staff"] = "unknown"
    contact: str | None = None
    record_id: str | None = None
    name: str | None = None
    risk: Literal["possible_impersonation", "unverified_account_change"] | None = None
    detail: str = ""
    claimed_staff: Staff | None = None


def normalized_contact(raw: str | None) -> str | None:
    if not raw:
        return None
    value = raw.strip()
    if value.isascii() and re.fullmatch(r"[^@\s<>]+@[^@\s<>]+\.[^@\s<>]+", value):
        return value.lower()

    # The synthetic register labels non-dialable demo numbers with this suffix.
    value = value.removesuffix(" (demo)")
    if not re.fullmatch(r"\+?[0-9() -]+", value):
        return None
    digits = re.sub(r"[() -]", "", value)
    if digits.startswith("00"):
        digits = "+" + digits[2:]
    elif digits.startswith("0"):
        digits = "+60" + digits[1:]
    digits = digits.removeprefix("+")
    return digits if re.fullmatch(r"[1-9][0-9]{6,14}", digits) else None


ROLE = r"(?:owner|boss|CEO|CFO|managing director|director|manager)"
CLAIM = re.compile(
    rf"\b(?:i am|i['’]m|this is|it['’]s|as)\s+(?:(?:your|the|company)\s+){{0,2}}{ROLE}\b"
    rf"|\b(?:your\s+)?{ROLE}\s+(?:speaking|here)\b",
    re.IGNORECASE,
)
TRANSFER = re.compile(
    r"(?:^\s*|[.!?;:,\n–—]\s*|\b(?:please|kindly|tolong|can you|could you|need you to|"
    r"want you to|you must)\s+)"
    r"(?:(?:transfer|wire|pay|bayar|pindahkan|(?:make|arrange)\s+(?:a|the)\s+(?:payment|transfer))\b"
    r"|send\s+(?:funds\b|money\b|(?:RM|MYR)\s*[0-9]))",
    re.IGNORECASE,
)
NEW_PAYEE = re.compile(
    r"\b(?:to|for)\s+(?:(?:a|the|this|our)\s+)?"
    r"(?:new|first[- ]time|unregistered)\s+(?:payee|beneficiary|supplier|vendor|recipient|account)\b",
    re.IGNORECASE,
)
CHANGE_NOTICE = re.compile(
    r"\b(?:new|updated|changed|replacement)\s+(?:(?:payment|bank)\s+)?(?:account|details)\b"
    r"|\b(?:account|bank(?:ing)? details)\s+(?:(?:has|have|is|been|now)\s+)*(?:changed|updated)\b"
    r"|\b(?:change|update|replace)\s+(?:(?:our|the|your|my|supplier['’]s|bank)\s+)*(?:account|details)\b",
    re.IGNORECASE,
)


def claims_name(text: str, person: Staff) -> bool:
    # A signature or self-introduction can claim a name without stating a role.
    names = {re.escape(person.name), re.escape(person.name.split()[0])}
    name = "(?:" + "|".join(names) + ")"
    return bool(
        re.search(
            rf"\b(?:this is|i am|i['’]m|it['’]s)\s+{name}\b"
            rf"|\b{name}\s+here\b"
            rf"|(?:^|[-–—\n])\s*{name}(?:,\s*(?:the\s+)?{ROLE})?[.!]?\s*(?:$|\n)",
            text,
            re.IGNORECASE,
        )
    )


def new_destination(text: str, fields: Fields | None, register: "Register") -> bool:
    if fields and fields.supplier:
        supplier = register.resolve_supplier(fields.supplier)
        if supplier is None:
            return True
        if fields.bank and fields.account:
            return register.bank_name(fields.bank) != register.bank_name(
                supplier.bank
            ) or normalized_account(fields.account) != normalized_account(
                supplier.account
            )
    if NEW_PAYEE.search(text):
        return True
    # During an extraction outage, use a complete, explicitly labelled destination.
    account = re.search(
        rf"\baccount\s+({ACCOUNT})(?![\w/-]|[ \t-]*[0-9]|\.[0-9])", text, re.IGNORECASE
    )
    if account:
        digits = normalized_account(account[1])
        return all(digits != normalized_account(s.account) for s in register.suppliers)
    return False


def assess_sender(
    text: str,
    sender: str | None,
    register: "Register | None",
    fields: Fields | None,
    extraction: Extraction | None,
) -> SenderAssessment:
    evidence = SenderAssessment(contact=sender)
    if register is None:
        return evidence
    contact = normalized_contact(sender)
    if contact:
        matches = [
            (kind, record)
            for kind, records in (
                ("supplier", register.suppliers),
                ("staff", register.staff),
            )
            for record in records
            if contact
            in {normalized_contact(record.phone), normalized_contact(record.email)}
        ]
        if len(matches) == 1:
            kind, record = matches[0]
            return SenderAssessment(
                status=kind, record_id=record.id, name=record.name, contact=sender
            )

    claimed = [person for person in register.staff if claims_name(text, person)]
    if len(claimed) == 1:
        evidence.claimed_staff = claimed[0]
    transfer = TRANSFER.search(text)
    if (
        transfer
        and (
            claimed
            or CLAIM.search(text)
            or (extraction and "claimed_authority" in extraction.concerns)
        )
        and new_destination(text[transfer.start() :], fields, register)
    ):
        evidence.risk = "possible_impersonation"
        evidence.detail = "An unlisted sender claims internal authority and directs payment to an unregistered payee or destination."
    elif CHANGE_NOTICE.search(text):
        evidence.risk = "unverified_account_change"
        evidence.detail = "An unlisted sender announced an account change. Verify it through a saved company contact."
    return evidence
