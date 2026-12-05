"""Rolling spend and pending reservations for an owner-verified destination."""

from .extraction import Extraction, Fields, amount_sen
from .orders import normalized_name
from .screening import Reason, same_destination, screen


def apply_owner_budget(store, result, record=None):
    supplier = result.supplier
    fields = result.fields
    if (
        not supplier
        or supplier.verification_source != "owner"
        or supplier.trust_ceiling_sen is None
        or not fields
        or not fields.invoice
        or not result.amount_sen
        or not same_destination(store.register, supplier, fields)
    ):
        return
    codes = {reason.code for reason in result.reasons}
    exception = (
        record
        and record.owner_exception
        and record.challenge
        and record.challenge.status == "confirmed"
        and record.owner_exception == supplier.verification_id
    )
    if exception and result.verdict == "ASK" and "owner_limit" in codes:
        result.reasons = [
            reason
            for reason in result.reasons
            if reason.code not in {"owner_limit", "unusual_amount"}
        ]
        if not result.reasons:
            result.verdict = "ACT"
            result.next_action = "review_for_approval"
            result.reasons = [
                Reason(
                    code="owner_exception",
                    detail="The owner confirmed this invoice and revision.",
                )
            ]
    if result.verdict != "ACT":
        return

    amounts = {}
    reserved = False
    # Committed spending and actual reservations have priority. Admit legacy
    # candidates oldest first under the new allowance; a prior approval alone
    # cannot preserve an unlimited set of pre-migration reservations.
    rows = sorted(
        store.owner_reservations(),
        key=lambda row: (
            row["event"] not in {"released", "owner_budget_reserved"},
            row["created_at"],
            row["id"],
        ),
    )
    for row in rows:
        content = row["content"]
        raw = (content.get("extraction") or {}).get("fields")
        if not raw:
            continue
        previous = Fields.model_validate(raw)
        payee = store.register.resolve_supplier(previous.supplier)
        if row["event"] == "released":
            paid_supplier = (
                (content.get("closed_result") or {}).get("supplier") or {}
            ).get("id")
            if paid_supplier != supplier.id:
                continue
        elif (
            not payee
            or payee.id != supplier.id
            or not same_destination(store.register, supplier, previous)
        ):
            continue
        if not previous.invoice or not previous.amount:
            continue
        if row["event"] == "verification_confirmed":
            # Older replies did not store the post-verification verdict. A
            # confirmed contact alone did not clear unrelated risk findings.
            source = content["source"]
            historical = screen(
                source["text"],
                content["method"],
                Extraction.model_validate(content["extraction"]),
                store.register,
                source.get("sender"),
            )
            if historical.verdict != "ACT" and not (
                historical.verdict == "ASK"
                and {r.code for r in historical.reasons}
                == {"unverified_account_change"}
            ):
                continue
        amount = amount_sen(previous.amount)
        if not amount:
            continue
        invoice = normalized_name(previous.invoice)
        additional = max(amount - amounts.get(invoice, 0), 0)
        if (
            row["event"] not in {"released", "owner_budget_reserved"}
            and sum(amounts.values()) + additional > supplier.trust_ceiling_sen
        ):
            continue
        amounts[invoice] = max(amounts.get(invoice, 0), amount)
        if record and row["id"] == record.id:
            reserved = True

    if reserved:
        return
    invoice = normalized_name(fields.invoice)
    amounts[invoice] = max(amounts.get(invoice, 0), result.amount_sen)
    total = sum(amounts.values())
    if total > supplier.trust_ceiling_sen and not exception:
        result.verdict = "ASK"
        result.next_action = "verify_destination"
        result.reasons = [
            Reason(
                code="owner_limit",
                detail=(
                    f"Pending and released invoices including this request total RM{total / 100:,.2f} "
                    f"within 24 hours. The owner's limit is RM{supplier.trust_ceiling_sen / 100:,.2f}."
                ),
            )
        ]
    elif record:
        store.save(record, "owner_budget_reserved")
