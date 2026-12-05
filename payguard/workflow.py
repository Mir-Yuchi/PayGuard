import secrets
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .autonomy import apply_mode, observe_model_result
from .database import Store, transaction
from .extraction import Extraction, extract
from .orders import Payment, approved_order_matches, normalized_account
from .owner_budget import apply_owner_budget
from .request import Request
from .screening import (
    DeniedDestination,
    DeniedPayee,
    Method,
    Reason,
    Result,
    Supplier,
    apply_split,
    same_destination,
    screen,
)
from .senders import normalized_contact
from .split import risk_groups

router = APIRouter()
demo_router = APIRouter()
MAX_CODE_ATTEMPTS = 5


class Revision(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=1)


class Comparison(Revision):
    payee: str = Field(min_length=1, max_length=200)
    bank: str = Field(min_length=1, max_length=200)
    account: str = Field(min_length=1, max_length=64)
    amount_sen: int = Field(gt=0, strict=True)


class Edit(Request, Revision):
    pass


class Reply(Revision):
    challenge_id: UUID
    code: str = Field(pattern=r"^[0-9]{6}$", max_length=6)
    answer: Literal["confirm", "deny"]


class Challenge(BaseModel):
    correction: bool = False
    id: UUID
    role: Literal["supplier", "owner"]
    contact: str
    status: Literal["pending", "confirmed", "denied", "expired"] = "pending"
    expires_at: datetime


class IssuedChallenge(Challenge):
    failed_attempts: int = 0
    subject: Literal["destination", "instruction"] | None = None
    reused_by: str | None = None
    code: str
    basis: list[str | None]


class Record(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    revision: int = 1
    source: Request
    method: Method = "model"
    extraction: Extraction | None = None
    state: Literal["screened", "approved", "released", "rejected"] = "screened"
    approval_revision: int | None = None
    approval_basis: list[str | None] | None = None
    comparison_basis: list[str | None] | None = None
    receipt_id: UUID | None = None
    owner_exception: str | None = None
    challenge: IssuedChallenge | None = None
    last_change: str | None = None
    closed_result: Result | None = None


class Review(BaseModel):
    created_at: datetime
    released_at: datetime | None
    id: UUID
    revision: int
    source: Request
    result: Result
    state: Literal["screened", "approved", "released", "rejected"]
    challenge: Challenge | None
    approval_revision: int | None
    receipt_id: UUID | None
    available_actions: list[str]
    verification_reuse_count: int | None
    last_change: str | None


def load(store: Store, request_id: UUID, revision: int | None = None) -> Record:
    record = Record.model_validate(store.get(request_id))
    if revision is not None and record.revision != revision:
        raise HTTPException(409, "The request changed. Reload its latest revision.")
    return record


def destination_basis(result: Result) -> list[str | None]:
    supplier = result.supplier
    if supplier is None:
        return []
    return [supplier.id, supplier.bank, supplier.account, supplier.verification_id]


def independent_contact(contact_record, source: Request) -> str | None:
    sender = normalized_contact(source.sender)
    if source.sender is not None and sender is None:
        return None
    for contact in (contact_record.phone, contact_record.email):
        identity = normalized_contact(contact)
        if not identity or identity == sender:
            continue
        if sender is None:
            # With no originating address, only a different transport is independent.
            if source.channel in {"whatsapp", "sms"} and "@" not in identity:
                continue
            if source.channel == "email" and "@" in identity:
                continue
        return contact
    return None


def current_result(store, record):
    if record.closed_result is not None:
        return record.closed_result
    result = screen(
        record.source.text,
        record.method,
        record.extraction,
        store.register,
        record.source.sender,
        include_message_split=False,
    )
    challenge = record.challenge
    if challenge and challenge.status == "denied":
        if not any(r.code == "denied_destination" for r in result.reasons):
            result.reasons.insert(
                0,
                Reason(
                    code="denied_instruction",
                    detail="The independent recipient denied this request.",
                ),
            )
        result.verdict = "BLOCK"
        result.next_action = "escalate"
    if (
        challenge
        and challenge.status == "confirmed"
        and result.verdict == "ASK"
        and result.supplier
        and result.supplier.verification_id == str(challenge.id)
    ):
        result.reasons = [
            r for r in result.reasons if r.code != "unverified_account_change"
        ]
        if not result.reasons:
            result.verdict = "ACT"
            result.next_action = "review_for_approval"
            result.reasons = [
                Reason(
                    code="verified_destination",
                    detail="The supplier independently confirmed this destination.",
                )
            ]
    apply_split(store, record.source, record.extraction, result, record.id)
    apply_owner_budget(store, result, record)
    # An availability incident restricts new decisions. A prior approval still
    # needs the same revision, registry evidence and passing business rules.
    if (
        store.autonomy.get("ordinary_supervision")
        and record.state == "approved"
        and record.approval_revision == record.revision
        and record.approval_basis == destination_basis(result)
        and record.comparison_basis is None
    ):
        return result
    return apply_mode(result, store)


def comparison_basis(store, result):
    if not any(r.code == "supervised_mode" for r in result.reasons):
        return None
    return [
        *destination_basis(result),
        str(result.amount_sen),
        str(store.autonomy.get("epoch", 0)),
    ]


def active_verification_id(store, result):
    # Supervision changes the human approval steps, not the verified destination.
    if result.supplier and (result.verdict == "ACT" or comparison_basis(store, result)):
        return result.supplier.verification_id
    return None


def eligible(store, record, result):
    basis = comparison_basis(store, result)
    return result.verdict == "ACT" or (
        basis is not None and basis == record.comparison_basis
    )


def verification_target(store, record, result, correction=False):
    f = result.fields
    if (
        not f
        or not (f.supplier or "").strip()
        or not all([f.bank, f.account, result.amount_sen])
        or not record.extraction
        or record.extraction.instruction_count != 1
    ):
        return None
    codes = {r.code for r in result.reasons}
    supplier = result.supplier
    if correction:
        if result.verdict != "BLOCK":
            return None
        if "owner_denied_destination" in codes:
            # A fresh owner reply can resolve only the recorded denial.
            if codes - {
                "owner_denied_destination",
                "denied_instruction",
                "unknown_supplier",
                "destination_changed",
                "unverified_account_change",
                "owner_limit",
                "unusual_amount",
            }:
                return None
        elif "denied_destination" not in codes or not supplier:
            return None
    elif result.verdict != "ASK" or not codes.intersection(
        {
            "destination_changed",
            "unknown_supplier",
            "unverified_account_change",
            "owner_limit",
        }
    ):
        return None
    # A correction or an older callback cannot make a blocked group trusted.
    if "split_payment" in codes or store.split_window.blocked(
        risk_groups(store.register, f)
    ):
        return None
    if (
        supplier
        and supplier.verification_source != "owner"
        and "owner_denied_destination" not in codes
    ):
        role = "supplier"
        recipient = supplier
    else:
        owners = [
            s
            for s in store.register.staff
            if s.role and s.role.casefold() == "owner" and s.may_instruct_payments
        ]
        if len(owners) != 1:
            return None
        role = "owner"
        recipient = owners[0]
    contact = independent_contact(recipient, record.source)
    if not contact:
        return None
    basis = [
        *destination_basis(result),
        role,
        recipient.id,
        contact,
        store.register.bank_name(f.bank),
        normalized_account(f.account),
        str(result.amount_sen),
    ]
    if correction and "owner_denied_destination" in codes:
        basis.extend(
            [f.supplier, *sorted(d.event_id for d in store.register.owner_denials(f))]
        )
    elif correction:
        basis.extend(
            sorted(
                d.event_id
                for d in store.register.denied_destinations
                if supplier
                and d.supplier_id == supplier.id
                and store.register.bank_name(d.bank) == store.register.bank_name(f.bank)
                and normalized_account(d.account) == normalized_account(f.account)
            )
        )
    return role, contact, basis


def disputes_destination(store, challenge):
    if challenge.subject is not None:
        return challenge.subject == "destination"
    # Legacy challenges saved the directory's bank/account at issue, followed
    # by role, recipient, contact, requested bank/account and amount.
    basis = challenge.basis
    if len(basis) < 10 or not all((basis[1], basis[2], basis[7], basis[8])):
        return False
    return (
        store.register.bank_name(basis[1]) != basis[7]
        or normalized_account(basis[2]) != basis[8]
    )


def competing_supplier_confirmation(store, record, result):
    c = record.challenge
    supplier = result.supplier
    fields = result.fields
    if (
        not c
        or c.correction
        or c.role != "supplier"
        or len(c.basis) != 10
        or not supplier
        or supplier.verification_source != "supplier"
        or not supplier.verification_id
        or supplier.verification_id in (c.basis[3], str(c.id))
        or not fields
        or not fields.bank
        or not fields.account
        or not result.amount_sen
        or not disputes_destination(store, c)
        or not same_destination(store.register, supplier, fields)
    ):
        return False
    contact = independent_contact(supplier, record.source)
    expected = [
        "supplier",
        supplier.id,
        contact,
        store.register.bank_name(fields.bank),
        normalized_account(fields.account),
        str(result.amount_sen),
    ]
    if c.basis[0] != supplier.id or c.contact != contact or c.basis[4:] != expected:
        return False
    if c.reused_by == supplier.verification_id:
        return True
    # A later return to the same account is a different change. Check that
    # the accepted reply started from the same directory revision as this one.
    event = store.conn.execute(
        """SELECT e.details->'challenge' AS challenge FROM pgd_events e
           JOIN pgd_reviews r ON e.review_id=r.id
           WHERE r.workspace=%s AND e.event='verification_confirmed'
             AND e.details->'challenge'->>'id'=%s""",
        (store.name, supplier.verification_id),
    ).fetchone()
    return bool(
        event
        and not event["challenge"].get("correction")
        and event["challenge"]["basis"][:4] == c.basis[:4]
    )


def check_code_lock(challenge):
    if (
        challenge
        and challenge.failed_attempts >= MAX_CODE_ATTEMPTS
        and challenge.expires_at > datetime.now(UTC)
    ):
        raise HTTPException(429, "Verification locked until the code expires")


def start_challenge(store, record, result, correction=False):
    target = verification_target(store, record, result, correction)
    if target:
        role, contact, basis = target
        record.challenge = IssuedChallenge(
            id=uuid4(),
            correction=correction,
            subject=(
                "instruction"
                if result.supplier
                and same_destination(store.register, result.supplier, result.fields)
                else "destination"
            ),
            role=role,
            contact=contact,
            basis=basis,
            expires_at=datetime.now(UTC) + timedelta(minutes=15),
            code=f"{secrets.randbelow(1000000):06d}",
        )
        return True
    return False


def view(store, record, row=None):
    result = current_result(store, record)
    if record.state == "approved" and (
        record.approval_basis != destination_basis(result)
        or not eligible(store, record, result)
    ):
        record.state = "screened"
        record.approval_basis = record.approval_revision = None
        record.last_change = (
            "Approval removed because the current checks or supplier record changed."
        )
        store.save(record, "approval_invalidated")
    if (
        record.challenge
        and record.challenge.status == "pending"
        and record.challenge.expires_at <= datetime.now(UTC)
    ):
        record.challenge.status = "expired"
        store.save(record, "verification_expired")
    if (
        record.state == "screened"
        and record.challenge is None
        and start_challenge(store, record, result)
    ):
        store.save(record, "verification_requested")
    verification_id = active_verification_id(store, result)
    reused = (
        record.state in {"screened", "approved"}
        and verification_id
        and record.challenge
        and record.challenge.status in {"pending", "expired"}
        and competing_supplier_confirmation(store, record, result)
    )
    if reused and record.challenge.reused_by != verification_id:
        # Hide the settled task from the clerk. Its original recipient can
        # still dispute the destination before expiry or closure.
        record.challenge.reused_by = verification_id
        store.save(
            record,
            "verification_reused",
            reused_verification_id=verification_id,
        )
    actions = []
    if record.state in {"screened", "approved"}:
        actions = ["edit", "reject"]
        if eligible(store, record, result):
            actions.append("release" if record.state == "approved" else "approve")
        elif comparison_basis(store, result):
            actions.append("manual_compare")
    if row is None:
        row = store.review_rows(review_id=record.id).fetchone()
    return Review(
        created_at=row["created_at"].astimezone(UTC),
        released_at=row["released_at"].astimezone(UTC) if row["released_at"] else None,
        **record.model_dump(
            exclude={
                "method",
                "extraction",
                "approval_basis",
                "comparison_basis",
                "closed_result",
                "challenge",
            }
        ),
        result=result,
        available_actions=actions,
        verification_reuse_count=(
            store.verification_reuse_count(result.supplier.verification_id)
            if result.supplier and result.supplier.verification_id
            else None
        ),
        challenge=Challenge(**record.challenge.model_dump())
        if record.challenge
        and not reused
        and not any(r.code == "split_payment" for r in result.reasons)
        else None,
    )


def finish_check(request_id, revision, source):
    # The revision reservation has already invalidated the old approval. No model call holds a database lock.
    method, extraction = extract(source.text, source.channel)
    with transaction() as store:
        if method == "model":
            observe_model_result(store, success=extraction is not None)
        record = load(store, request_id)
        if record.revision != revision:
            conflict = "The request changed. Reload its latest revision."
        elif record.state in {"released", "rejected"}:
            conflict = "Request is closed"
        else:
            record.method = method
            record.extraction = extraction
            result = current_result(store, record)
            start_challenge(store, record, result)
            store.save(
                record,
                "screened",
                reused_verification_id=active_verification_id(store, result),
            )
            return view(store, record)
    # A stale response still observed one model result. Commit that observation
    # without writing any evidence into the replacement revision.
    raise HTTPException(409, conflict)


@router.post("/requests", response_model=Review)
def create_request(source: Request):
    with transaction() as store:
        record = Record(source=source)
        store.save(record, "created")
    return finish_check(record.id, record.revision, source)


@router.get("/requests", response_model=list[Review])
def list_requests(pending: bool = True):
    with transaction() as store:
        return [
            view(store, Record.model_validate(row["content"]), row)
            for row in store.review_rows(pending=pending)
        ]


@router.get("/requests/{request_id}", response_model=Review)
def get_request(request_id: UUID):
    with transaction() as store:
        return view(store, load(store, request_id))


@router.post("/requests/{request_id}/edit", response_model=Review)
def edit_request(request_id: UUID, command: Edit):
    source = Request.model_validate(command.model_dump(exclude={"revision"}))
    with transaction() as store:
        old = load(store, request_id, command.revision)
        if old.state in {"released", "rejected"}:
            raise HTTPException(409, "Request is closed")
        check_code_lock(old.challenge)
        if source == old.source and old.extraction is not None:
            c = old.challenge
            if (
                old.state == "screened"
                and c
                and c.status in {"pending", "expired"}
                and c.expires_at <= datetime.now(UTC)
                and start_challenge(
                    store, old, current_result(store, old), correction=c.correction
                )
            ):
                store.save(old, "verification_reissued")
            return view(store, old)
        previous = current_result(store, old)
        change = "Source changed. Checks run on the new revision."
        if old.state == "approved":
            suffix = (
                previous.fields.account[-4:]
                if previous.fields and previous.fields.account
                else None
            )
            change = (
                f"Approval removed. Previous approved account ended in {suffix}."
                if suffix
                else "Approval removed after the source changed."
            )
        record = Record(
            id=old.id, revision=old.revision + 1, source=source, last_change=change
        )
        store.save(record, "edited")
    return finish_check(record.id, record.revision, source)


@router.post("/requests/{request_id}/manual-compare", response_model=Review)
def manual_compare(request_id: UUID, command: Comparison):
    with transaction() as store:
        record = load(store, request_id, command.revision)
        result = current_result(store, record)
        basis = comparison_basis(store, result)
        if record.state != "screened" or basis is None:
            raise HTTPException(
                409, "This revision is not eligible for supervised comparison"
            )
        supplier = store.register.resolve_supplier(command.payee)
        if (
            not supplier
            or supplier.id != result.supplier.id
            or store.register.bank_name(command.bank)
            != store.register.bank_name(result.fields.bank)
            or normalized_account(command.account)
            != normalized_account(result.fields.account)
            or command.amount_sen != result.amount_sen
        ):
            raise HTTPException(
                409, "The manual comparison differs from the checked revision"
            )
        if record.comparison_basis != basis:
            record.comparison_basis = basis
            record.last_change = (
                "The clerk compared the payee, bank, full account and amount."
            )
            store.save(record, "manually_compared")
        return view(store, record)


@router.post("/requests/{request_id}/approve", response_model=Review)
def approve(request_id: UUID, command: Revision):
    with transaction() as store:
        record = load(store, request_id, command.revision)
        result = current_result(store, record)
        if record.state not in {"screened", "approved"} or not eligible(
            store, record, result
        ):
            raise HTTPException(409, "This revision is not eligible for approval")
        if record.state != "approved":
            record.state = "approved"
            record.approval_revision = record.revision
            record.approval_basis = destination_basis(result)
            store.save(record, "approved")
        return view(store, record)


@router.post("/requests/{request_id}/release", response_model=Review)
def release(request_id: UUID, command: Revision):
    with transaction() as store:
        record = load(store, request_id, command.revision)
        if record.state == "released":
            return view(store, record)
        result = current_result(store, record)
        if (
            record.state != "approved"
            or record.approval_revision != record.revision
            or not eligible(store, record, result)
            or record.approval_basis != destination_basis(result)
        ):
            raise HTTPException(
                409, "A current approval and successful checks are required"
            )
        fields = result.fields
        supplier = result.supplier
        store.register.payments.append(
            Payment(
                supplier_id=supplier.id,
                invoice_no=fields.invoice,
                amount=Decimal(result.amount_sen) / 100,
                bank=fields.bank,
                account=fields.account,
            )
        )
        if approved_order_matches(
            record.source.text,
            fields.order_ref,
            supplier.id,
            result.amount_sen,
            store.register.approved_orders,
        ):
            next(
                o for o in store.register.approved_orders if o.id == fields.order_ref
            ).status = "paid"
        store.save_registry()
        record.state = "released"
        record.receipt_id = uuid4()
        record.closed_result = result
        record.last_change = "Demo payment released."
        store.save(record, "released")
        return view(store, record)


@router.post("/requests/{request_id}/reject", response_model=Review)
def reject(request_id: UUID, command: Revision):
    with transaction() as store:
        record = load(store, request_id, command.revision)
        if record.state == "released":
            raise HTTPException(409, "Released requests are closed")
        if record.state != "rejected":
            record.closed_result = current_result(store, record)
            record.state = "rejected"
            record.approval_revision = record.approval_basis = None
            store.save(record, "rejected")
        return view(store, record)


@demo_router.get("/demo/inbox/{challenge_id}")
def mock_inbox(challenge_id: UUID):
    with transaction() as store:
        row = store.conn.execute(
            """SELECT content FROM pgd_reviews WHERE workspace=%s
            AND content->'challenge'->>'id'=%s""",
            (store.name, str(challenge_id)),
        ).fetchone()
        if not row:
            raise HTTPException(404, "No current recipient challenge")
        record = Record.model_validate(row["content"])
        c = record.challenge
        if (
            c.status != "pending"
            or c.expires_at <= datetime.now(UTC)
            or record.state not in {"screened", "approved"}
        ):
            raise HTTPException(409, "The verification request has closed")
        result = current_result(store, record)
        target = verification_target(store, record, result, correction=c.correction)
        if not (
            record.state == "screened" and target and target[2] == c.basis
        ) and not competing_supplier_confirmation(store, record, result):
            raise HTTPException(409, "The verification is no longer available")
        return {
            "mocked": True,
            "challenge_id": c.id,
            "request_id": record.id,
            "revision": record.revision,
            "contact": c.contact,
            "role": c.role,
            "code": c.code,
        }


@router.post("/requests/{request_id}/correction", response_model=Review)
def request_correction(request_id: UUID, command: Revision):
    with transaction() as store:
        record = load(store, request_id, command.revision)
        result = current_result(store, record)
        if record.state != "screened" or not verification_target(
            store, record, result, correction=True
        ):
            raise HTTPException(409, "This request cannot start a verified correction")
        check_code_lock(record.challenge)
        if (
            not record.challenge
            or not record.challenge.correction
            or record.challenge.status != "pending"
            or record.challenge.expires_at <= datetime.now(UTC)
        ):
            start_challenge(store, record, result, correction=True)
            store.save(record, "correction_requested")
        return view(store, record)


@demo_router.post("/requests/{request_id}/mock-reply", response_model=Review)
def mock_reply(request_id: UUID, command: Reply):
    with transaction() as store:
        record = load(store, request_id, command.revision)
        c = record.challenge
        if c and c.id == command.challenge_id:
            check_code_lock(c)
        if (
            not c
            or c.id != command.challenge_id
            or c.status != "pending"
            or record.state not in {"screened", "approved"}
            or (record.state == "approved" and command.answer != "deny")
            or c.expires_at <= datetime.now(UTC)
        ):
            raise HTTPException(409, "The recipient challenge is stale or closed")
        result = current_result(store, record)
        correction = any(
            r.code in {"denied_destination", "owner_denied_destination"}
            for r in result.reasons
        )
        if correction != c.correction:
            raise HTTPException(
                409, "The verification predates a change in the denial record."
            )
        target = verification_target(store, record, result, correction)
        current_target = record.state == "screened" and target and target[2] == c.basis
        late_denial = command.answer == "deny" and competing_supplier_confirmation(
            store, record, result
        )
        if not current_target and not late_denial:
            raise HTTPException(
                409, "The contact or destination changed. Request a new verification."
            )
        if not secrets.compare_digest(c.code, command.code):
            c.failed_attempts += 1
            locked = c.failed_attempts >= MAX_CODE_ATTEMPTS
            if locked:
                c.status = "expired"
                c.code = ""
            store.save(record, "verification_code_rejected")
            # Return the rejection after committing the counter and audit event.
            return JSONResponse(
                status_code=429 if locked else 403,
                content={
                    "detail": "Verification locked until the code expires"
                    if locked
                    else "Incorrect verification code"
                },
            )
        f = result.fields
        supplier = result.supplier
        c.status = "denied" if command.answer == "deny" else "confirmed"
        c.code = ""
        if command.answer == "deny":
            if supplier is None and c.role == "owner":
                store.register.denied_payees.append(
                    DeniedPayee(
                        name=f.supplier,
                        bank=f.bank,
                        account=f.account,
                        event_id=str(c.id),
                    )
                )
            if supplier and not correction and disputes_destination(store, c):
                store.register.denied_destinations.append(
                    DeniedDestination(
                        supplier_id=supplier.id,
                        bank=f.bank,
                        account=f.account,
                        event_id=str(c.id),
                    )
                )
            record.last_change = "The independent recipient denied this instruction."
        elif (
            c.role == "owner"
            and supplier
            and not correction
            and supplier.verification_source == "owner"
            and store.register.bank_name(supplier.bank)
            == store.register.bank_name(f.bank)
            and normalized_account(supplier.account) == normalized_account(f.account)
            and any(r.code == "owner_limit" for r in result.reasons)
        ):
            record.owner_exception = supplier.verification_id
            record.last_change = (
                "The owner confirmed this invoice and revision above the rolling limit."
            )
        else:
            existing_owner_limit = (
                supplier.trust_ceiling_sen
                if supplier and supplier.verification_source == "owner"
                else None
            )
            if not supplier:
                supplier = Supplier(
                    id=f"VER-{uuid4()}",
                    name=f.supplier,
                    bank=f.bank,
                    account=f.account,
                    amount_min=0,
                    amount_max=Decimal(result.amount_sen) / 100,
                )
                store.register.suppliers.append(supplier)
            if correction:
                corrected = store.register.owner_denials(f)
                if corrected:
                    store.register.denied_payees = [
                        denial
                        for denial in store.register.denied_payees
                        if denial not in corrected
                    ]
                store.register.denied_destinations = [
                    d
                    for d in store.register.denied_destinations
                    if not (
                        d.supplier_id == supplier.id
                        and store.register.bank_name(d.bank)
                        == store.register.bank_name(f.bank)
                        and normalized_account(d.account)
                        == normalized_account(f.account)
                    )
                ]
            supplier.bank = f.bank
            supplier.account = f.account
            supplier.verification_id = str(c.id)
            supplier.verified_at = datetime.now(UTC).isoformat()
            supplier.verification_source = c.role
            if c.role == "owner":
                if existing_owner_limit is None:
                    supplier.trust_ceiling_sen = result.amount_sen
                    supplier.amount_max = Decimal(result.amount_sen) / 100
                else:
                    record.owner_exception = supplier.verification_id
            record.last_change = f"Destination verified by independent {c.role} reply."
        store.save_registry()
        store.save(record, f"verification_{c.status}")
        return view(store, record)
