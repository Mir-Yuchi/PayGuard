"""Rolling workspace exposure to a new payee or an unverified destination."""

import re
from collections import defaultdict
from uuid import UUID

from .extraction import (
    TEMPLATE,
    Extraction,
    Fields,
    amount_sen,
    grounded_fields,
    payment_evidence_issue,
)
from .installments import installment_members
from .orders import normalized_account, normalized_name
from .senders import normalized_contact

LIMIT_SEN = 5_000_000
PAY_PREFIX = r"(?:[-*•]\s+|\d{1,2}[.)]\s+)?(?:then\s+)?(?:please\s+)?pay\s+"
CLAUSE_BREAK = re.compile(rf"(?:\.\s*|;\s*|[\r\n]+)\s*(?={PAY_PREFIX})", re.IGNORECASE)
CLAUSE_START = re.compile(rf"^{PAY_PREFIX}", re.IGNORECASE)


def destination_key(register, bank, account):
    return register.bank_name(bank), normalized_account(account or "")


def risk_groups(register, fields):
    payee = register.resolve_supplier(fields.supplier)
    groups = []
    if fields.bank and fields.account:
        destination = destination_key(register, fields.bank, fields.account)
        if payee and destination == destination_key(
            register, payee.bank, payee.account
        ):
            return []
        groups.append(("destination", *destination))
    if fields.supplier and not payee:
        groups.append(("payee", normalized_name(fields.supplier)))
    return groups


def explicit_instructions(text):
    """Accept only a complete list of independently quotable payment clauses."""
    text = re.sub(
        r"(?im)^[ \t]*\d{1,2}[.)][ \t]+(?=(?:then\s+)?(?:please\s+)?pay\s+)", "", text
    )
    clauses = CLAUSE_BREAK.split(text.strip())
    if len(clauses) < 2:
        return []
    instructions = []
    invoices = {}
    for clause in clauses:
        compact = " ".join(clause.split())
        lead = CLAUSE_START.match(compact)
        if not lead:
            return []
        canonical = "Please pay " + compact[lead.end() :]
        match = TEMPLATE.fullmatch(canonical)
        if not match:
            return []
        fields = Fields(**match.groupdict())
        invoice = normalized_name(fields.supplier), normalized_name(fields.invoice)
        evidence = (
            amount_sen(fields.amount),
            normalized_name(fields.bank),
            normalized_account(fields.account),
        )
        if invoice in invoices and evidence != invoices[invoice]:
            return []
        invoices[invoice] = evidence
        instructions.append((compact, fields))
    return instructions


def members(register, instructions):
    groups = defaultdict(dict)
    for text, fields in instructions:
        amount = amount_sen(fields.amount) if fields.amount else None
        if not amount:
            continue
        payee = register.resolve_supplier(fields.supplier)
        identity = (
            payee.id if payee else normalized_name(fields.supplier or ""),
            normalized_name(fields.invoice or text),
        )
        for group in risk_groups(register, fields):
            # A copied or disputed invoice cannot count as another instruction.
            previous = groups[group].get(identity, amount)
            groups[group][identity] = min(previous, amount)
    return groups


def multi_members(register, text):
    explicit = explicit_instructions(text)
    if explicit:
        return members(register, explicit)
    return installment_members(register, text)


def source_members(register, text, parsed, sender=None):
    grouped = multi_members(register, text)
    if grouped:
        return grouped
    if parsed and parsed.instruction_count == 1:
        fields = grounded_fields(text, parsed.fields)
        supplier = register.resolve_supplier(fields.supplier) if register else None
        if fields == parsed.fields and not payment_evidence_issue(
            text,
            fields,
            require_complete=False,
            channel_contact=normalized_contact(sender),
            supplier_phone=normalized_contact(supplier.phone) if supplier else None,
        ):
            return members(register, [(text, fields)])
    return {}


def merge_members(target, additions):
    for identity, amount in additions.items():
        target[identity] = min(target.get(identity, amount), amount)


def split_detail(groups, history):
    for group, additions in groups.items():
        combined = history.get(group, {}).copy()
        merge_members(combined, additions)
        total = sum(combined.values())
        if len(combined) >= 2 and total > LIMIT_SEN:
            target = (
                "unverified destination" if group[0] == "destination" else "new payee"
            )
            return f"{len(combined)} distinct instructions to the same {target} total RM{total // 100:,}.{total % 100:02d} in the last 24 hours (limit RM50,000)."
    return None


def message_split_detail(register, text):
    return split_detail(multi_members(register, text), {})


class SplitWindow:
    def __init__(self, register, rows):
        self.current_ids: set[UUID] = set()
        self.groups = defaultdict(dict)
        for row in rows:
            self.current_ids.add(row["id"])
            record = row["content"]
            parsed = (
                Extraction.model_validate(record["extraction"])
                if record.get("extraction")
                else None
            )
            for group, additions in source_members(
                register,
                record["source"]["text"],
                parsed,
                record["source"].get("sender"),
            ).items():
                merge_members(self.groups[group], additions)

    def blocked(self, groups):
        return split_detail({group: {} for group in groups}, self.groups)
