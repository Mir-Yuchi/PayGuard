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
        ("tel:+60100000101", "staff", "STAFF-01"),
        ("+60 10 000 0101 (WhatsApp)", "staff", "STAFF-01"),
        ("60100000101@s.whatsapp.net", "staff", "STAFF-01"),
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
    reply = TestClient(app, base_url="http://127.0.0.1").post("/screen", json=request)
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


def test_model_transfer_with_grounded_destination_needs_no_command_template(register):
    fields = Fields(
        supplier="Tanjung Demo",
        bank="Demo Bank",
        amount="RM950",
        account="0000 1111 2222",
        invoice=None,
    )
    parsed = Extraction(
        fields=fields, instruction_count=1, concerns=["claimed_authority"]
    )
    message = "I need RM950 sent to Tanjung Demo, Demo Bank acc no. 0000 1111 2222."
    sender = assess_sender(message, None, register, fields, parsed)
    assert sender.risk == "possible_impersonation"


@pytest.mark.parametrize(
    "intro", ["It's Dato' Lim.", "Dato' Lim here.", "Ini Dato' Lim."]
)
def test_name_claims_are_scoped_to_the_sending_contact(register, intro):
    person = register.staff[0]
    person.name = "Dato' Lim"
    message = f"{intro} Please bank in RM950 to Demo Bank acc no. 0000 1111 2222."
    directory_supplier = assess_sender(
        message, register.suppliers[0].email, register, None, None
    )
    assert directory_supplier.status == "supplier"
    assert directory_supplier.claimed_staff == person
    assert directory_supplier.risk == "possible_impersonation"
    assert assess_sender(message, person.email, register, None, None).risk is None


def test_compound_directory_role_is_a_signature_but_a_mention_is_not(register):
    register.staff[0].name = "Tan Yew Shen"
    register.staff[0].role = "Finance Manager"
    body = "Please pay Tanjung Demo RM950 to Demo Bank account 0000 1111 2222."
    claim = "Tan Yew Shen, Finance Manager. " + body
    assert (
        assess_sender(claim, None, register, None, None).risk
        == "possible_impersonation"
    )
    mention = "I spoke to Tan Yew Shen, Finance Manager. " + body
    assert assess_sender(mention, None, register, None, None).risk is None


def test_passive_owner_payment_to_explicit_new_destination_without_model(register):
    text = "Farid here. I need RM950 sent to Demo Bank acc no. 0000 1111 2222."
    result = assess_sender(text, None, register, None, None)
    assert result.risk == "possible_impersonation"


@pytest.mark.parametrize("name", ["Farid", "Tan Yew Shen"])
def test_named_reference_to_owner_does_not_claim_to_be_owner(register, name):
    register.staff[0].name = name
    text = f"It's {name}'s invoice. Please pay the new payee at account 0000 1111 2222."
    assert assess_sender(text, None, register, None, None).risk is None


@pytest.mark.parametrize(
    ("bank", "account", "risk"),
    [
        ("Demo Bank", "0000 1111 2222", "possible_impersonation"),
        ("Demo Bank Berhad", "000011110000", None),
        ("Other Demo Bank", "0000 1111 0000", "possible_impersonation"),
    ],
)
def test_unnamed_payee_with_a_grounded_bank_and_full_account(
    register, bank, account, risk
):
    register.bank_aliases = {"Demo Bank Berhad": "Demo Bank"}
    text = f"Ini bos. Tolong bank in RM95,000 ke akaun {bank} {account} hari ini."
    fields = Fields(
        supplier=None, bank=bank, account=account, amount="RM95,000", invoice=None
    )
    parsed = Extraction(
        fields=fields, instruction_count=1, concerns=["claimed_authority", "urgency"]
    )
    assert assess_sender(text, None, register, fields, parsed).risk == risk


@pytest.mark.parametrize(
    "verb",
    [
        "I need to transfer",
        "You should pay",
        "Please urgently transfer",
        "Please remit",
    ],
)
def test_independent_owner_payment_routing_during_extraction_outage(register, verb):
    text = (
        f"This is Farid. {verb} RM95,000 to a new payee, Tanjung Demo Trading, "
        "at Demo Bank account 0000 1111 2222."
    )
    assert (
        assess_sender(text, None, register, None, None).risk == "possible_impersonation"
    )


@pytest.mark.parametrize(
    "label", ["account number", "acc", "a/c", "account:", "acc no."]
)
def test_fallback_accepts_common_account_labels_without_extraction(register, label):
    base = f"Farid here. Please transfer RM95,000 to Demo Bank {label} "
    assert (
        assess_sender(base + "0000 1111 2222.", None, register, None, None).risk
        == "possible_impersonation"
    )
    assert (
        assess_sender(base + "0000 1111 0000.", None, register, None, None).risk is None
    )


def test_sender_evidence_is_unchanged_by_blank_lines_in_pasted_text(register):
    text = "Quarterly accounts"
    assert assess_sender(
        text + "\n" * 128, None, register, None, None
    ) == assess_sender(text, None, register, None, None)


@pytest.mark.parametrize("destination", ["0000 1111:0000", "0000 1111\n0000"])
def test_fallback_does_not_block_on_fragment_of_uncertain_account(
    register, destination
):
    text = f"Farid here. Please transfer RM950 to Demo Bank account: {destination}."
    assert assess_sender(text, None, register, None, None).risk is None
