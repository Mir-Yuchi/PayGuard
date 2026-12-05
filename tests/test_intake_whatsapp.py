from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from payguard import extraction
from payguard.main import create_app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("PAYGUARD_DEMO", "1")
    monkeypatch.setenv("PAYGUARD_DATABASE_URL", "dbname=payguard_test")
    monkeypatch.setenv("PAYGUARD_WORKSPACE", str(uuid4()))
    monkeypatch.setattr(extraction, "model_extract", lambda *_: None)
    with TestClient(
        create_app(), base_url="http://127.0.0.1", client=("127.0.0.1", 51000)
    ) as api:
        yield api


def webhook():
    # Incoming text example from Meta's messages webhook reference.
    # https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "102290129340398",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "metadata": {
                                "display_phone_number": "15550783881",
                                "phone_number_id": "106540352242922",
                            },
                            "contacts": [
                                {
                                    "profile": {"name": "Sheena Nelson"},
                                    "wa_id": "16505551234",
                                    "user_id": "US.13491208655302741918",
                                }
                            ],
                            "messages": [
                                {
                                    "from": "16505551234",
                                    "from_user_id": "US.13491208655302741918",
                                    "id": "wamid.HBgLMTY1MDM4Nzk0MzkVAgASGBQzQTRBNjU5OUFFRTAzODEwMTQ0RgA=",
                                    "timestamp": "1749416383",
                                    "text": {"body": "Does it come in another color?"},
                                    "type": "text",
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


def test_meta_received_text_creates_a_normal_review(client):
    review = client.post("/intake/whatsapp", json=webhook())
    assert review.status_code == 200, review.text
    data = review.json()
    assert data["source"] == {
        "channel": "whatsapp",
        "sender": "16505551234",
        "text": "Does it come in another color?",
    }
    assert client.get(f"/requests/{data['id']}").json() == data


def test_payment_receives_sender_and_amount_from_message(client):
    payload = webhook()
    value = payload["entry"][0]["changes"][0]["value"]
    message = value["messages"][0]
    message["from"] = "60100000999"
    message["text"]["body"] = (
        "Please pay Meranti Office Supply RM4,800 for INV-1048 "
        "to Maybank account 0012 3400 7841."
    )
    response = client.post("/intake/whatsapp", json=payload)
    assert response.status_code == 200
    review = response.json()
    assert review["source"]["sender"] == "60100000999"
    assert review["result"]["amount_sen"] == 480000
    assert review["result"]["verdict"] == "ACT"


@pytest.mark.parametrize(
    "kind", ["status", "image", "batch", "blank", "no_sender", "nul"]
)
def test_invalid_or_unsupported_notification_creates_no_review(client, kind):
    payload = webhook()
    value = payload["entry"][0]["changes"][0]["value"]
    message = value["messages"][0]
    if kind == "status":
        del value["messages"]
        value["statuses"] = [{"status": "delivered"}]
    elif kind == "image":
        message["type"] = "image"
    elif kind == "batch":
        value["messages"].append(message.copy())
    elif kind == "blank":
        message["text"]["body"] = " "
    elif kind == "nul":
        message["text"]["body"] = "Hello\x00"
    else:
        del message["from"]
    response = client.post("/intake/whatsapp", json=payload)
    assert response.status_code == 422, response.text
    assert client.get("/requests", params={"pending": False}).json() == []
