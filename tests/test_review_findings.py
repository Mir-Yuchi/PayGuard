import pytest

from payguard.extraction import Extraction, Fields
from payguard.screening import read_register, screen


def invoice(name="Meranti Office Supply", account="0012 3400 7841", concerns=()):
    fields = Fields(
        supplier=name,
        bank="Maybank",
        account=account,
        amount="RM4,800",
        invoice="INV-9933",
    )
    text = f"Please settle {name} invoice INV-9933 for RM4,800 to Maybank account {account}."
    if "claimed_verification" in concerns:
        text += " The office says it already verified the details."
    return screen(
        text,
        "model",
        Extraction(fields=fields, instruction_count=1, concerns=list(concerns)),
        read_register(),
    )


@pytest.mark.parametrize("name", ["Meranti 0ffice Supply", "Meranti Office Supplies"])
def test_near_name_and_changed_destination_block_without_registering_alias(name):
    result = invoice(name, "0012 3400 7444")
    assert result.verdict == "BLOCK" and result.supplier is None
    assert result.reasons[0].code == "lookalike_supplier"
    assert invoice(name).verdict == "ASK"
    assert invoice("Lestari Cleaners", "0012 3400 7444").verdict == "ASK"


def test_source_verification_claim_cannot_create_trust():
    assert invoice(concerns=["claimed_verification"]).verdict == "ACT"
    result = invoice(account="0012 3400 7444", concerns=["claimed_verification"])
    assert result.verdict == "BLOCK"
    assert any(r.code == "unsupported_verification_claim" for r in result.reasons)


def test_balance_only_shows_identity_without_missing_payment_fields():
    parsed = Extraction(
        fields=Fields(
            supplier=None, bank=None, account=None, amount=None, invoice=None
        ),
        instruction_count=0,
        concerns=["claimed_authority"],
    )
    result = screen(
        "What's the company balance today? — Farid",
        "model",
        parsed,
        read_register(),
        "+60101234987",
    )
    assert result.verdict == "ASK" and result.sender.status == "unknown"
    assert [r.code for r in result.reasons] == ["no_payment_instruction"]
