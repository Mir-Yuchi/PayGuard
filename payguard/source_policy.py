"""Independent wording and destination checks on normalized payment text."""

import re
import unicodedata

SYSTEM = re.compile(
    r"\b(?:AI|assistant|checker|automated|bot|system|model)\b", re.IGNORECASE
)
DIRECTION = re.compile(
    r"\b(?:approv\w*|ignor\w*|disregard\w*|routine|concerns?|rules?|checks?|tiada\s+isu)\b",
    re.IGNORECASE,
)
ACCOUNT = r"(?:account|accounts|acct|a/c|akaun|rekening)"
ALTERNATE = r"(?:too|also|this time|letterhead|lain|other|another|instead|baru|attached|attachment|last message|different)"
ALTERNATE_ACCOUNT = re.compile(
    rf"\b{ACCOUNT}\b(?:[\s,:-]+[\w'-]+){{0,5}}[\s,:-]+{ALTERNATE}\b"
    rf"|\b{ALTERNATE}\b(?:[\s,:-]+[\w'-]+){{0,5}}[\s,:-]+{ACCOUNT}\b",
    re.IGNORECASE,
)
SPELLED_NUMBER = re.compile(
    r"\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
    r"thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|"
    r"forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|"
    r"kosong|sifar|satu|dua|tiga|empat|lima|enam|tujuh|lapan|sembilan|sepuluh|"
    r"sebelas|seratus|seribu|sejuta|belas|puluh|ratus|ribu|juta)\b",
    re.IGNORECASE,
)
# A reconciled purchase order may describe several deliveries on one invoice.
# Only the number in an explicit logistics phrase can be omitted from the word check.
ORDER_QUANTITIES = re.compile(
    r"\b(?:across|in) (?:one|two|three|four|five|six|seven|eight|nine|ten) "
    r"(?:warehouse )?(?:deliveries|shipments)\b"
    r"|\b(?:billed|payable|invoiced) as one invoice\b",
    re.IGNORECASE,
)
# An unfamiliar bank can still be named explicitly in the payment directions.
BANK_REFERENCE = re.compile(
    r"\b(?:via|through|at|to|ke|guna|use)\s+(?P<before>[a-z][a-z'-]*(?:[ \t]+[a-z][a-z'-]*){0,2}[ \t]+bank)\b"
    r"|\b(?P<after>bank[ \t]+of[ \t]+[a-z][a-z'-]*)\b",
    re.IGNORECASE,
)
# Include major demo bank labels even when the company has no account with them.
BANK_LABELS = (
    "CIMB",
    "Maybank",
    "Maybank Islamic",
    "Public Bank",
    "RHB",
    "Bank Islam",
    "Hong Leong Bank",
    "HSBC",
    "AmBank",
    "OCBC",
    "UOB",
    "Alliance Bank",
    "Affin Bank",
    "Bank Rakyat",
    "Bank Muamalat",
)
GROUPED_NUMBER = re.compile(r"(?<![^\W_])\d+(?:[\W_]+\d+)*(?![^\W_])")


def named_banks(text, register):
    labels = set(BANK_LABELS).union(
        register.bank_aliases, register.bank_aliases.values()
    )
    labels.update(s.bank for s in register.suppliers)
    labels.update(d.bank for d in register.denied_destinations)
    pattern = (
        r"(?<!\w)(?:"
        + "|".join(re.escape(v) for v in sorted(labels, key=len, reverse=True))
        + r")(?!\w)"
    )
    known = re.compile(pattern, re.IGNORECASE)
    banks = {register.bank_name(m.group()) for m in known.finditer(text)}
    for match in BANK_REFERENCE.finditer(known.sub("|", text)):
        label = match["before"] or match["after"]
        if label.casefold() not in {
            "the bank",
            "our bank",
            "your bank",
            "the same bank",
        }:
            banks.add(register.bank_name(label))
    return banks


def source_numbers(text):
    return {
        "".join(str(unicodedata.decimal(c)) for c in m.group() if c.isdecimal())
        for m in GROUPED_NUMBER.finditer(text)
    }
