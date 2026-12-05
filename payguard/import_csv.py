"""Preview and append suppliers from a local demo CSV."""

import csv
import io
from collections import Counter
from typing import Annotated, Literal
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from .database import transaction
from .orders import normalized_account, normalized_name
from .screening import Supplier, similar_payee
from .senders import normalized_contact
from .split import destination_key

router = APIRouter()
COLUMNS = ("name", "bank", "account", "phone", "email")
MAX_BYTES = 256 * 1024


class Change(BaseModel):
    current: str | None
    incoming: str | None


class RowResult(BaseModel):
    name: str
    status: Literal["new", "changed", "unchanged", "conflict"]
    changes: dict[str, Change] = Field(default_factory=dict)
    reason: str | None = None


class ImportResult(BaseModel):
    dry_run: bool
    added_count: int
    rows: list[RowResult]


async def csv_payload(request: Request) -> bytes:
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "text/csv"
    ):
        raise HTTPException(415, "Expected text/csv")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > MAX_BYTES:
            raise HTTPException(413, "CSV exceeds 256 KiB")
        payload.extend(chunk)
    return bytes(payload)


def parse_suppliers(payload):
    try:
        reader = csv.reader(
            io.StringIO(payload.decode("utf-8-sig"), newline=""), strict=True
        )
        header = next(reader, [])
        if sorted(header) != sorted(COLUMNS):
            raise HTTPException(
                422, "Expected the columns name, bank, account, phone, email"
            )
        suppliers = []
        for row in reader:
            if not row:
                continue
            if len(suppliers) >= 500:
                raise HTTPException(413, "CSV exceeds 500 suppliers")
            if len(row) != len(header) or any(
                len(cell) > 320 or (cell and not cell.isprintable()) for cell in row
            ):
                raise HTTPException(422, f"Invalid cells on CSV line {reader.line_num}")
            values = {k: v.strip() for k, v in zip(header, row, strict=True)}
            for key in ("phone", "email"):
                raw = values[key]
                contact = normalized_contact(raw)
                if raw and (not contact or ("@" in contact) != (key == "email")):
                    raise HTTPException(
                        422, f"Invalid {key} on CSV line {reader.line_num}"
                    )
                values[key] = raw or None
            # CSV contains neither a verified amount range nor an owner authorization.
            supplier = Supplier(
                id=f"CSV-{uuid4()}", amount_min=0, amount_max=0, **values
            )
            suppliers.append(supplier)
        if not suppliers:
            raise HTTPException(422, "CSV contains no suppliers")
        return suppliers
    except (UnicodeError, csv.Error, ValidationError) as exc:
        raise HTTPException(422, "Invalid UTF-8 CSV or supplier details") from exc


def destination(register, supplier):
    return destination_key(register, supplier.bank, supplier.account)


def contacts(party):
    return {normalized_contact(c) for c in (party.phone, party.email) if c} - {None}


def changes_for(register, saved, incoming):
    compared = {
        "bank": register.bank_name,
        "account": normalized_account,
        "phone": normalized_contact,
        "email": normalized_contact,
    }
    changes = {}
    for key, normalize in compared.items():
        before = getattr(saved, key, None)
        after = getattr(incoming, key)
        if before == after:
            continue
        if before is None or after is None or normalize(before) != normalize(after):
            changes[key] = Change(current=before, incoming=after)
    return changes


def plan_import(store, suppliers):
    register = store.register
    incoming = [s for s in suppliers if not register.resolve_supplier(s.name)]
    name_counts = Counter(normalized_name(s.name) for s in incoming)
    dest_counts = Counter(destination(register, s) for s in incoming)
    contact_counts = Counter(c for s in incoming for c in contacts(s))
    known_contacts = {
        c for party in (*register.suppliers, *register.staff) for c in contacts(party)
    }
    reserved = {
        destination(register, s)
        for s in (
            *register.suppliers,
            *register.denied_destinations,
            *register.denied_payees,
        )
    }
    known_labels = [name for s in register.suppliers for name in (s.name, *s.aliases)]
    active = store.conn.execute(
        """SELECT content->'extraction'->'fields' AS fields FROM pgd_reviews
           WHERE workspace=%s AND content->>'state' IN ('screened','approved')""",
        (store.name,),
    )
    pending_names = set()
    for row in active:
        fields = row["fields"] or {}
        if fields.get("supplier"):
            pending_names.add(normalized_name(fields["supplier"]))
        if fields.get("account") and fields.get("bank"):
            reserved.add(destination_key(register, fields["bank"], fields["account"]))

    rows = []
    additions = []
    for supplier in suppliers:
        saved = register.resolve_supplier(supplier.name)
        if saved:
            changes = changes_for(register, saved, supplier)
            rows.append(
                RowResult(
                    name=supplier.name,
                    status="changed" if changes else "unchanged",
                    changes=changes,
                )
            )
            continue
        name = normalized_name(supplier.name)
        dest = destination(register, supplier)
        sender_contacts = contacts(supplier)
        reason = None
        if (
            name_counts[name] > 1
            or dest_counts[dest] > 1
            or any(contact_counts[c] > 1 for c in sender_contacts)
        ):
            reason = "Conflicting supplier identities in the CSV"
        elif dest in reserved or name in pending_names:
            reason = "Destination already recorded or payment under review"
        elif sender_contacts & known_contacts or any(
            similar_payee(name, label) for label in known_labels
        ):
            reason = "Name or contact overlaps the directory"
        elif store.split_window.blocked([("payee", name), ("destination", *dest)]):
            reason = "Destination has a pending split-payment hold"
        if reason:
            rows.append(RowResult(name=supplier.name, status="conflict", reason=reason))
        else:
            rows.append(
                RowResult(
                    name=supplier.name,
                    status="new",
                    changes=changes_for(register, None, supplier),
                )
            )
            additions.append(supplier)
    return rows, additions


@router.post(
    "/suppliers/import",
    response_model=ImportResult,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "text/csv": {
                    "schema": {"type": "string"},
                    "example": "name,bank,account,phone,email\nKedah Papers,Maybank,000045678901,+60123334222,kedah@example.org\n",
                }
            },
        }
    },
)
def import_suppliers(
    payload: Annotated[bytes, Depends(csv_payload)], dry_run: bool = False
):
    suppliers = parse_suppliers(payload)
    with transaction() as store:
        rows, additions = plan_import(store, suppliers)
        if additions and not dry_run:
            store.register.suppliers.extend(additions)
            store.save_registry()
        return ImportResult(
            dry_run=dry_run, added_count=0 if dry_run else len(additions), rows=rows
        )
