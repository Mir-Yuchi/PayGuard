"""Local demo workspace with serialized registry updates and an append-only event log."""

import os
from contextlib import contextmanager
from functools import cached_property, lru_cache

import psycopg
from fastapi import HTTPException
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import ValidationError

from .extraction import Extraction, amount_sen, grounded_fields, normalize_text
from .orders import normalized_account, normalized_name
from .screening import DeniedPayee, Register, read_register
from .split import SplitWindow


@lru_cache(maxsize=8)
def initialize(dsn: str):
    with psycopg.connect(dsn) as conn:
        conn.execute("SELECT pg_advisory_xact_lock(72846219)")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pgd_workspaces (
                name text PRIMARY KEY, registry jsonb NOT NULL
            )""")
        conn.execute("""
            ALTER TABLE pgd_workspaces ADD COLUMN IF NOT EXISTS autonomy jsonb NOT NULL DEFAULT '{}'""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pgd_control_runs (
                id uuid PRIMARY KEY, workspace text NOT NULL REFERENCES pgd_workspaces,
                details jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
            )""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pgd_mode_events (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
                workspace text NOT NULL REFERENCES pgd_workspaces,
                mode text NOT NULL, reason text,
                created_at timestamptz NOT NULL DEFAULT clock_timestamp()
            )""")
        conn.execute("""
            CREATE INDEX IF NOT EXISTS pgd_mode_events_workspace
            ON pgd_mode_events(workspace, id DESC)""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pgd_reviews (
                id uuid PRIMARY KEY, workspace text NOT NULL REFERENCES pgd_workspaces,
                content jsonb NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
            )""")
        conn.execute("""
            CREATE INDEX IF NOT EXISTS pgd_reviews_workspace ON pgd_reviews(workspace, created_at)""")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS pgd_events (
                id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY, review_id uuid NOT NULL REFERENCES pgd_reviews,
                revision int NOT NULL, event text NOT NULL, details jsonb NOT NULL,
                created_at timestamptz NOT NULL DEFAULT now()
            )""")
        conn.execute("""
            CREATE INDEX IF NOT EXISTS pgd_release_time ON pgd_events(review_id, id)
            WHERE event='released'""")
        conn.execute("""
            CREATE INDEX IF NOT EXISTS pgd_revision_intake ON pgd_events(review_id, revision, created_at)
            WHERE event IN ('created', 'edited')""")


# Existing reviews get their original timestamps directly from the ledger.
REVIEW_ROWS = """
    SELECT r.content, r.created_at, (
        SELECT e.created_at FROM pgd_events e
        WHERE r.content->>'state'='released' AND e.review_id=r.id AND e.event='released'
        ORDER BY e.id LIMIT 1
    ) AS released_at
    FROM pgd_reviews r WHERE r.workspace=%s
"""


class Store:
    def __init__(self, conn, name, register, autonomy):
        self.conn = conn
        self.name = name
        self.autonomy = autonomy
        self.register: Register = register

    @cached_property
    def split_window(self):
        rows = self.conn.execute(
            """SELECT r.id, r.content FROM pgd_reviews r JOIN pgd_events e ON e.review_id=r.id
               AND e.revision=(r.content->>'revision')::int AND e.event IN ('created','edited')
               WHERE r.workspace=%s AND r.content->>'state' <> 'rejected'
               AND e.created_at >= statement_timestamp() - interval '24 hours'""",
            (self.name,),
        )
        return SplitWindow(self.register, rows)

    def owner_reservations(self):
        # Revisions and rejections release reservations. A release starts its
        # own 24-hour window even if the invoice was initially screened earlier.
        return self.conn.execute(
            """
            SELECT DISTINCT ON (r.id) r.id, r.content, e.event, e.created_at FROM pgd_reviews r
            JOIN pgd_events e ON e.review_id=r.id
              AND e.revision=(r.content->>'revision')::int
            WHERE r.workspace=%s AND e.created_at > clock_timestamp() - interval '24 hours'
              AND CASE r.content->>'state'
                  WHEN 'rejected' THEN false
                  WHEN 'released' THEN e.event='released'
                  ELSE e.event='owner_budget_reserved'
                       OR (e.event='screened' AND e.details ? 'reused_verification_id')
                       OR (e.event='verification_confirmed'
                           AND NOT (e.details ? 'owner_exception')
                           AND e.details->'challenge'->>'role'='owner')
                  END
            ORDER BY r.id, (e.event='owner_budget_reserved') DESC, e.id DESC
            """,
            (self.name,),
        )

    def restore_owner_denials(self):
        # Legacy owners could deny an unregistered payee before the register had a
        # place to store it. Rebuild only exact, independently answered challenges.
        events = self.conn.execute(
            """
            SELECT e.id, e.event, e.details, (
                SELECT min(p.id) FROM pgd_events p
                WHERE p.review_id=e.review_id AND p.revision=e.revision
                  AND p.details->'challenge'->>'id'=e.details->'challenge'->>'id'
                  AND p.details->'challenge'->>'status'='pending'
            ) AS issued
            FROM pgd_events e JOIN pgd_reviews r ON r.id=e.review_id
            WHERE r.workspace=%s AND e.event IN ('verification_denied','verification_confirmed')
              AND e.details->'challenge'->'basis'->>0='owner'
            ORDER BY e.id
            """,
            (self.name,),
        )
        denied = {}
        for event in events:
            details = event["details"]
            challenge = details["challenge"]
            basis = challenge["basis"]
            if len(basis) != 6 or not details.get("extraction"):
                continue
            source = details.get("source") or {}
            if not isinstance(source.get("text"), str):
                continue
            try:
                parsed = Extraction.model_validate(details["extraction"])
            except ValidationError:
                continue
            fields = grounded_fields(normalize_text(source["text"]), parsed.fields)
            if (
                parsed.instruction_count != 1
                or not (fields.supplier or "").strip()
                or not fields.bank
                or not fields.account
                or not fields.amount
                or basis[3:]
                != [
                    self.register.bank_name(fields.bank),
                    normalized_account(fields.account),
                    str(amount_sen(fields.amount)),
                ]
            ):
                continue
            key = (normalized_name(fields.supplier), basis[3], basis[4])
            if (
                event["event"] == "verification_denied"
                and challenge["status"] == "denied"
            ):
                denied[key] = (
                    event["id"],
                    DeniedPayee(
                        name=fields.supplier,
                        bank=fields.bank,
                        account=fields.account,
                        event_id=challenge["id"],
                    ),
                )
            elif (
                event["event"] == "verification_confirmed"
                and challenge["status"] == "confirmed"
                and key in denied
                and (event["issued"] or 0) > denied[key][0]
            ):
                del denied[key]
        self.register.denied_payees = [entry for _, entry in denied.values()]
        self.save_registry()

    def save_registry(self):
        self.__dict__.pop("split_window", None)
        self.conn.execute(
            "UPDATE pgd_workspaces SET registry=%s WHERE name=%s",
            (Jsonb(self.register.model_dump(mode="json")), self.name),
        )

    def review_rows(self, *, review_id=None, pending=False):
        if review_id is not None:
            return self.conn.execute(
                REVIEW_ROWS + " AND r.id=%s", (self.name, review_id)
            )
        return self.conn.execute(
            REVIEW_ROWS
            + " AND (NOT %s OR r.content->>'state' IN ('screened','approved')) ORDER BY r.created_at DESC",
            (self.name, pending),
        )

    def get(self, review_id):
        row = self.conn.execute(
            "SELECT content FROM pgd_reviews WHERE workspace=%s AND id=%s",
            (self.name, review_id),
        ).fetchone()
        if not row:
            raise HTTPException(404, "Request not found")
        return row["content"]

    def verification_reuse_count(self, verification_id: str) -> int:
        row = self.conn.execute(
            """
            SELECT count(DISTINCT e.review_id) AS uses
            FROM pgd_events e JOIN pgd_reviews r ON r.id = e.review_id
            WHERE r.workspace = %s AND e.event IN ('screened', 'verification_reused')
              AND e.details->>'reused_verification_id' = %s
              AND NOT EXISTS (
                SELECT 1 FROM pgd_events origin WHERE origin.review_id = r.id
                  AND origin.event = 'verification_confirmed'
                  AND origin.details->'challenge'->>'id' = %s
              )
            """,
            (self.name, verification_id, verification_id),
        ).fetchone()
        return row["uses"]

    def save(self, record, event: str, *, reused_verification_id: str | None = None):
        self.save_content(record.model_dump(mode="json"), event, reused_verification_id)

    def save_content(self, content, event, reused_verification_id=None):
        self.__dict__.pop("split_window", None)
        self.conn.execute(
            """
            INSERT INTO pgd_reviews (id, workspace, content) VALUES (%s,%s,%s)
            ON CONFLICT (id) DO UPDATE SET content=EXCLUDED.content WHERE pgd_reviews.workspace=EXCLUDED.workspace
        """,
            (content["id"], self.name, Jsonb(content)),
        )
        # The event log preserves immutable snapshots of the source and the evidence at each action.
        if reused_verification_id:
            content["reused_verification_id"] = reused_verification_id
        if content.get("challenge"):
            content["challenge"] = {
                k: v for k, v in content["challenge"].items() if k != "code"
            }
        self.conn.execute(
            "INSERT INTO pgd_events (review_id,revision,event,details,created_at) VALUES (%s,%s,%s,%s,clock_timestamp())",
            (content["id"], content["revision"], event, Jsonb(content)),
        )


def database_dsn():
    return os.getenv("PAYGUARD_DATABASE_URL", "dbname=payguard_demo")


@contextmanager
def transaction():
    from .autonomy import ensure_active_configuration

    dsn = database_dsn()
    name = os.getenv("PAYGUARD_WORKSPACE", "demo")
    try:
        initialize(dsn)
        with psycopg.connect(dsn, row_factory=dict_row) as conn:
            lock = (
                "SELECT registry, autonomy FROM pgd_workspaces WHERE name=%s FOR UPDATE"
            )
            row = conn.execute(lock, (name,)).fetchone()
            if row is None:
                seed = read_register()
                if seed is None:
                    raise HTTPException(503, "Company register unavailable")
                conn.execute(
                    """
                    INSERT INTO pgd_workspaces(name,registry) VALUES (%s,%s) ON CONFLICT DO NOTHING
                """,
                    (name, Jsonb(seed.model_dump(mode="json"))),
                )
                row = conn.execute(lock, (name,)).fetchone()
            store = Store(
                conn, name, Register.model_validate(row["registry"]), row["autonomy"]
            )
            if ensure_active_configuration(store):
                # A rejected payment must not roll back revocation of earlier approvals.
                conn.commit()
                row = conn.execute(lock, (name,)).fetchone()
                store = Store(
                    conn,
                    name,
                    Register.model_validate(row["registry"]),
                    row["autonomy"],
                )
            if "denied_payees" not in row["registry"]:
                store.restore_owner_denials()
            yield store
    except psycopg.OperationalError:
        raise HTTPException(503, "Demo PostgreSQL is unavailable") from None
