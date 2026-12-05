import pytest
from fastapi.testclient import TestClient

from payguard.extraction import Extraction, Fields
from payguard.main import SUPPLIER_REQUEST, app
from payguard.screening import Register
from payguard.senders import assess_sender

pytestmark = pytest.mark.usefixtures("snapshot_screening")


@pytest.fixture
def register():
    return Register(
        synthetic=True,
        suppliers=[
            {
                "id": "SUP-01",
                "name": "Meranti Office Supply",
                "bank": "Demo Bank",
                "account": "0000 1111 0000",
                "amount_min": 100,
                "amount_max": 1000,
                "phone": "+60 00 000 0000 (demo)",
                "email": "aina@meranti.example",
            }
        ],
        payments=[],
        staff=[
            {
                "id": "STAFF-01",
                "name": "Farid",
                "role": "owner",
                "phone": "+60 10 000 0101",
                "email": "farid@contoh.example",
            }
        ],
    )


@pytest.mark.parametrize(
    ("contact", "kind", "record_id"),
    [
        ("+60000000000", "supplier", "SUP-01"),
        (" AINA@MERANTI.EXAMPLE ", "supplier", "SUP-01"),
        ("010-000 0101", "staff", "STAFF-01"),
        ("0060 (10) 000-0101", "staff", "STAFF-01"),
        ("60100000101", "staff", "STAFF-01"),
        ("farid@contoh.example", "staff", "STAFF-01"),
        ("farid@cont0h.example", "unknown", None),
        ("unknown@contoh.example", "unknown", None),
        ("Farid <unknown@contoh.example>", "unknown", None),
        ("+60 10 000 0102", "unknown", None),
        (None, "unknown", None),
    ],
)
def test_contact_is_resolved_using_complete_directory_values(
    register, contact, kind, record_id
):
    sender = assess_sender("Current balance?", contact, register, None, None)
    assert (sender.status, sender.record_id, sender.risk) == (kind, record_id, None)


def test_a_shared_contact_cannot_establish_an_identity(register):
    register.staff[0].email = register.suppliers[0].email
    result = assess_sender(
        "Current balance?", register.staff[0].email, register, None, None
    )
    assert result.status == "unknown"


@pytest.mark.parametrize(
    "text",
    [
        "We have updated bank details. Please use them for future payments.",
        "Our bank account has changed to 0000 1111 9999.",
    ],
)
def test_unlisted_account_change_requires_independent_verification(register, text):
    sender = assess_sender(text, "+60 10 000 0999", register, None, None)
    assert sender.risk == "unverified_account_change"


def test_source_alone_can_establish_the_first_owner_transfer(register):
    inquiry = "What's the company balance today? — Farid\n"
    assert assess_sender(inquiry, None, register, None, None).risk is None
    text = inquiry + "Please transfer RM95,000 to Demo Bank account 0000 1111 2222."
    assert (
        assess_sender(text, None, register, None, None).risk == "possible_impersonation"
    )


def test_a_registered_destination_and_a_balance_inquiry_are_insufficient(register):
    text = (
        "This is your boss. Please transfer RM950 to Demo Bank account 0000 1111 0000."
    )
    assert assess_sender(text, None, register, None, None).risk is None
    inquiry = "This is the CEO. What's our balance after the transfer to a new payee?"
    assert assess_sender(inquiry, None, register, None, None).risk is None


def test_model_authority_concern_also_requires_a_transfer_and_new_payee(register):
    fields = Fields(
        supplier="Tanjung Demo Trading",
        amount="RM950",
        bank=None,
        account=None,
        invoice=None,
    )
    extraction = Extraction(
        fields=fields, instruction_count=1, concerns=["claimed_authority"]
    )
    transfer = "Based on my position here, please pay Tanjung Demo Trading RM950."
    assert (
        assess_sender(transfer, None, register, fields, extraction).risk
        == "possible_impersonation"
    )
    inquiry = "Is RM950 still our balance with Tanjung Demo Trading?"
    assert assess_sender(inquiry, None, register, fields, extraction).risk is None


def test_known_sender_does_not_clear_a_changed_destination():
    request = SUPPLIER_REQUEST | {
        "text": SUPPLIER_REQUEST["text"].replace("7841", "7847")
    }
    reply = TestClient(app).post("/screen", json=request)
    assert reply.status_code == 200
    result = reply.json()
    assert result["sender"]["status"] == "supplier"
    assert result["verdict"] == "ASK"
    assert "destination_changed" in {reason["code"] for reason in result["reasons"]}


def test_registered_aliases_cannot_supply_false_impersonation_evidence(register):
    register.suppliers[0].aliases = ["Meranti Office Supply Sdn Bhd"]
    register.bank_aliases = {"Demo Bank Berhad": "Demo Bank"}
    fields = Fields(
        supplier="Meranti Office Supply Sdn Bhd",
        amount="RM950",
        bank="Demo Bank Berhad",
        account="000011110000",
        invoice=None,
    )
    text = "Farid here, please pay Meranti Office Supply Sdn Bhd RM950 to Demo Bank Berhad account 000011110000."
    assert assess_sender(text, None, register, fields, None).risk is None
