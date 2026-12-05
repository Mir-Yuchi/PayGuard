"""Read explicitly denominated payment installments directed to one written account."""

import hashlib
import re
from decimal import Decimal

from .extraction import ACCOUNT, FROM_PHONE, NUMBER_GROUPS
from .orders import normalized_account, normalized_name

MONEY = re.compile(
    r"(?<!\w)(?:RM|MYR)\s*(?P<number>(?:\d{1,3}(?:[, ]\d{3}){1,3}|\d{1,12})(?:\.\d{1,2})?)(?P<k>[ \t]*k)?(?!\w|[.,]\d| \d{3}\b)",
    re.IGNORECASE,
)
ACCOUNT_LABEL = re.compile(
    rf"\b(?:account|acct|acc|a/c|akaun)\b(?:[ \t]+(?:number|no\.?|baru|new|bank|is|ialah))*"
    rf"[ \t:#=-]*(?P<account>{ACCOUNT})(?!\w|[. -]?\d)",
    re.IGNORECASE,
)
ACTION = re.compile(
    r"\b(?:pay|settle|transfer(?:s)?|send|remit|wire|bank[ -]in|bayar|buat bayaran|pindah(?:kan)?|masukkan|pecahkan|split)\b",
    re.IGNORECASE,
)
SCHEDULE = re.compile(
    r"\b(?:instal{1,2}ments?|tranches?|payments?\s*#?\d+|first|second|third|ansuran|bahagian|kali|"
    r"mon(?:day)?|tue(?:sday)?|wed(?:nesday)?|thu(?:rsday)?|fri(?:day)?|sat(?:urday)?|sun(?:day)?|"
    r"isnin|selasa|rabu|khamis|jumaat|sabtu|ahad|today|tomorrow|tonight|now|tmr|esok|lusa|hari ini|pagi|petang|sekarang|"
    r"\d{1,2}:\d{2}|\d{1,2}\s*(?:am|pm)|\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4})\b",
    re.IGNORECASE,
)
NON_PAYMENT = re.compile(
    r"\b(?:(?:invoice|invois) total|in total|sub[ -]?total|grand total|total|jumlah|balance|baki|tax|cukai|sst|fees?|discount|diskaun|"
    r"refund|reimburse(?:ment)?|budget|bajet|cost|kos|quotation|quote|already paid|previously paid|"
    r"paid|dibayar|sudah bayar|dah bayar|last week|minggu lepas)\b",
    re.IGNORECASE,
)
QUALIFIED = re.compile(
    r"\b(?:if|unless|either|or|instead|jika|kalau|atau|contoh|example|hypothetical|cancel(?:led)?|batal(?:kan)?|"
    r"ignore|(?:another|different|other) (?:payee|recipient|landlord|supplier)|penerima lain|do not (?:pay|transfer)|don['’]t (?:pay|transfer)|jangan (?:bayar|pindah))\b",
    re.IGNORECASE,
)
BREAK = re.compile(r"[;!\n]|[.,](?=\s|$)")
CONTINUATION = re.compile(
    r"[\s,;+&]*(?:(?:and|then|dan|kemudian|serta|lepas tu)\s+)?[\s,;+&]*", re.IGNORECASE
)
DATE = re.compile(r"\b(?:\d{4}[-/]\d{1,2}[-/]\d{1,2}|\d{1,2}[-/]\d{1,2}[-/]\d{2,4})\b")
BANK_LABEL = re.compile(
    r"\bbank\s*[:=]\s*([\w &'-]+?)(?=[.;,\n]|\s+(?:account|acct|akaun)\b|$)",
    re.IGNORECASE,
)


CONJUNCTION = re.compile(r"\b(?:and|then|dan|kemudian|serta)\b", re.IGNORECASE)
DEBIT_ACCOUNT = re.compile(
    r"\b(?:from|debit|dari|daripada)\s+(?:(?:our|the|my|company|new|bank|[A-Z][\w-]*|baru)\s+){0,3}(?:account|acct|a/c|akaun)\b",
    re.IGNORECASE,
)
RECIPIENT = re.compile(
    r"(?i:\b(?:to|kepada|ke))\s+([A-Z][a-zA-Z'-]*(?:[ \t]+[A-Z][a-zA-Z'-]*)*)"
)


def payment_amounts(text, matches):
    amounts = []
    previous_end = 0
    previous_accepted = False
    for index, match in enumerate(matches):
        before = text[previous_end : match.start()]
        after = text[
            match.end() : matches[index + 1].start()
            if index + 1 < len(matches)
            else len(text)
        ]
        left, right = BREAK.split(before)[-1], BREAK.split(after)[0]
        # Text after an amount belongs to it only up to the next conjunction.
        right = CONJUNCTION.split(right, maxsplit=1)[0]
        left = CONJUNCTION.split(left)[-1]
        applies = (
            ACTION.search(left)
            or SCHEDULE.search(left)
            or SCHEDULE.search(right)
            or (previous_accepted and CONTINUATION.fullmatch(before))
        )
        previous_accepted = bool(
            applies
            and not NON_PAYMENT.search(left)
            and not NON_PAYMENT.match(right.lstrip())
            and not before.rstrip().endswith(("-", "−", "="))
        )
        if previous_accepted:
            number = Decimal(match["number"].replace(",", "").replace(" ", ""))
            amount = int(number * (100000 if match["k"] else 100))
            if amount:
                amounts.append((index, amount))
        previous_end = match.end()
    return amounts


def shared_destination(register, text):
    bank_names = {s.bank for s in register.suppliers} | set(register.bank_aliases)
    bank_names.update(m[1].strip() for m in BANK_LABEL.finditer(text))
    bank_names.update(
        m[0] for m in re.finditer(r"\b[A-Z][\w&-]+ Bank\b(?!\s*[:=])", text)
    )
    bank_names.update(("CIMB", "Maybank", "RHB", "Public Bank"))
    mentioned = {
        register.bank_name(name)
        for name in bank_names
        if name and re.search(rf"(?<!\w){re.escape(name)}(?!\w)", text, re.IGNORECASE)
    }
    recipients = {
        normalized_name(m[1])
        for m in RECIPIENT.finditer(text)
        if register.bank_name(m[1]) not in mentioned and not SCHEDULE.fullmatch(m[1])
    }
    if len(mentioned) > 1 or len(recipients) > 1 or DEBIT_ACCOUNT.search(text):
        return None
    accounts = {normalized_account(m["account"]) for m in ACCOUNT_LABEL.finditer(text)}
    # A bank name immediately before a number can also label the destination.
    for name in bank_names:
        if name:
            for m in re.finditer(
                rf"(?<!\w){re.escape(name)}[ \t:#=-]+({ACCOUNT})(?!\w|[. -]?\d)",
                text,
                re.IGNORECASE,
            ):
                accounts.add(normalized_account(m[1]))
    if len(accounts) != 1:
        return None
    account = accounts.pop()
    # A second, unlabelled long number might be a different destination.
    residual = DATE.sub(" ", MONEY.sub(" ", FROM_PHONE.sub(" ", text)))
    for number in NUMBER_GROUPS.finditer(residual):
        digits = normalized_account(number[0])
        if digits.isdecimal() and len(digits) >= 8 and digits != account:
            return None
    bank = next(iter(mentioned), "")
    if any(
        normalized_account(s.account) == account
        and (not bank or register.bank_name(s.bank) == bank)
        for s in register.suppliers
    ):
        return None
    return ("destination", bank, account)


def installment_members(register, text):
    matches = list(MONEY.finditer(text))
    if len(matches) < 2 or not ACTION.search(text) or QUALIFIED.search(text):
        return {}
    amounts = payment_amounts(text, matches)
    if len(amounts) < 2:
        return {}
    ids = re.findall(r"\bINV[-\s]?\d+\b", text, re.IGNORECASE)
    if len({ref.casefold() for ref in ids}) != len(ids):
        return {}
    group = shared_destination(register, text)
    if not group:
        return {}
    # Re-screening or copying the same schedule preserves installment identity.
    source = hashlib.sha256(normalized_name(text).encode()).hexdigest()
    return {group: {(source, index): amount for index, amount in amounts}}
