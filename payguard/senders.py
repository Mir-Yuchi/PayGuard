import re
from typing import TYPE_CHECKING, Literal

from pydantic import BaseModel, Field

from .extraction import ACCOUNT, MONEY, NUMBER_GROUPS, Extraction, Fields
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
    local, _, domain = value.rpartition("@")
    if domain.lower() in {"s.whatsapp.net", "c.us"}:
        # A WhatsApp phone JID and its optional device suffix identify one number.
        jid = re.fullmatch(r"([0-9]+)(?::[0-9]+)?", local)
        if not jid:
            return None
        value = jid[1]
    elif value.lower().startswith("tel:"):
        value = value[4:].strip()
    elif value.isascii() and re.fullmatch(r"[^@\s<>:]+@[^@\s<>:]+\.[^@\s<>:]+", value):
        return value.lower()

    value = re.sub(r"\s*\((?:demo|whatsapp)\)$", "", value, flags=re.IGNORECASE)
    if not re.fullmatch(r"\+?[0-9(). -]+", value):
        return None
    digits = re.sub(r"[(). -]", "", value)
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
    r"want you to|I need to|you should|you must)\s+)"
    r"(?:urgently\s+)?"
    r"(?:(?:transfer|wire|remit|pay|bank\s+in|bayar(?:an)?|pindahkan|(?:make|arrange)\s+(?:a|the)\s+(?:payment|transfer))\b"
    r"|send\s+(?:funds\b|money\b|(?:RM|MYR)\s*[0-9])"
    rf"|I\s+need\s+{MONEY}\s+(?:sent|transferred|wired|paid)\s+to\b)",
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
ACCOUNT_LABEL = re.compile(
    r"\b(?:account|acc|a/c|akaun)\b(?:[ \t]+(?:number|no\.?))?[ \t]*[:#]?[ \t]*",
    re.IGNORECASE,
)
ACCOUNT_CONTINUES = re.compile(r"[\w/-]|[.:\s]+\d")


def claims_name(text: str, person: Staff) -> bool:
    # A signature or self-introduction can claim a name without stating a role.
    names = [re.escape(person.name)]
    first_name = person.name.split()[0]
    if first_name != person.name and first_name.isalpha():
        names.append(re.escape(first_name))
    # A possessive after a full name must not be retried as a first-name claim.
    name = "(?>" + "|".join(names) + ")"
    role = re.escape(person.role) if person.role else ROLE
    return bool(
        re.search(
            rf"\b(?:this is|i am|i['’]m|it['’]s|ini)\s+{name}\b(?!['’]s\b)"
            rf"|\b{name}\s+here\b"
            rf"|(?:^|[-–—\n])\s*{name},\s*(?:the\s+)?{role}(?=[.!\n]|$)"
            rf"|(?:^|[-–—\n])\s*{name}[.!]?\s*(?:$|\n)",
            text,
            re.IGNORECASE,
        )
    )


def new_destination(text: str, fields: Fields | None, register: "Register") -> bool:
    candidates = register.suppliers
    if fields and fields.supplier:
        supplier = register.resolve_supplier(fields.supplier)
        if supplier is None:
            return True
        candidates = [supplier]
    if fields and fields.bank and fields.account:
        bank = register.bank_name(fields.bank)
        account = normalized_account(fields.account)
        return not any(
            register.bank_name(candidate.bank) == bank
            and normalized_account(candidate.account) == account
            for candidate in candidates
        )
    if NEW_PAYEE.search(text):
        return True
    # During an extraction outage, use a complete, explicitly labelled destination.
    for label in ACCOUNT_LABEL.finditer(text):
        number = NUMBER_GROUPS.match(text, label.end())
        if not number or not re.fullmatch(ACCOUNT, number.group()):
            continue
        if ACCOUNT_CONTINUES.match(text, number.end()):
            continue
        digits = normalized_account(number.group())
        if all(digits != normalized_account(s.account) for s in candidates):
            return True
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
    # Preserve line boundaries used by signatures, but drop empty lines and
    # collapse padding before scanning prose. The original source stays intact.
    lines = (" ".join(line.split()) for line in text.splitlines())
    text = "\n".join(line for line in lines if line)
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
            evidence = SenderAssessment(
                status=kind, record_id=record.id, name=record.name, contact=sender
            )

    claimed = [person for person in register.staff if claims_name(text, person)]
    if len(claimed) == 1:
        evidence.claimed_staff = claimed[0]
    transfer = TRANSFER.search(text)
    # The caller passes source-grounded fields. A named account and amount
    # support a structured transfer even when its wording is unfamiliar.
    payment = transfer or (
        extraction
        and extraction.instruction_count == 1
        and fields
        and fields.amount
        and fields.account
    )
    authority = (
        claimed
        or CLAIM.search(text)
        or (extraction and "claimed_authority" in extraction.concerns)
    )
    mismatch = evidence.claimed_staff is not None and (
        evidence.status != "staff" or evidence.record_id != evidence.claimed_staff.id
    )
    if (
        payment
        and (mismatch or (evidence.status == "unknown" and authority))
        and new_destination(
            text[transfer.start() :] if transfer else text, fields, register
        )
    ):
        evidence.risk = "possible_impersonation"
        evidence.detail = (
            "The sending contact differs from the claimed staff member's directory contact. "
            "The payment names an unverified payee or destination."
            if mismatch
            else "An unlisted sender claims internal authority and directs payment to an unverified payee or destination."
        )
    elif evidence.status == "unknown" and CHANGE_NOTICE.search(text):
        evidence.risk = "unverified_account_change"
        evidence.detail = "An unlisted sender announced an account change. Verify it through a saved company contact."
    return evidence
