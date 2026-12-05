from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from test_workflow import api as workflow_api
from test_workflow import ok

api = workflow_api
FIXTURE = Path(__file__).parent / "fixtures" / "payment_request.eml"
BODY = "Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."


@pytest.fixture
def local_api(api):
    with TestClient(
        api.app, base_url="http://127.0.0.1", client=("127.0.0.1", 51000)
    ) as client:
        yield client


def post_email(client, payload, media_type="message/rfc822"):
    return client.post(
        "/intake/email", content=payload, headers={"Content-Type": media_type}
    )


def test_email_intake_creates_a_persisted_review(local_api):
    review = ok(post_email(local_api, FIXTURE.read_bytes()))
    source = {"channel": "email", "sender": "accounts@meranti.example", "text": BODY}
    assert review["source"] == source
    assert review["result"]["verdict"] == "ACT"
    assert ok(local_api.get(f"/requests/{review['id']}"))["source"] == source


@pytest.mark.parametrize(
    "payload",
    [
        b"Subject: Missing sender\r\n\r\nHello",
        b"From: barelocalname\r\n\r\nHello",
        b"From: a@example.org, b@example.org\r\n\r\nHello",
        b"From: a@example.org\r\nFrom: b@example.org\r\n\r\nHello",
        b"From: a@example.org\r\nContent-Type: text/html\r\n\r\n<p>Hello</p>",
        b"From: a@example.org\r\nContent-Type: text/plain; charset=unknown-charset\r\n\r\nHello",
        b"From: a@example.org\r\n\r\n \r\n",
    ],
)
def test_invalid_emails_do_not_create_requests(local_api, payload):
    assert post_email(local_api, payload).status_code == 422
    assert ok(local_api.get("/requests")) == []


def test_email_limits_raw_size_and_media_type(local_api):
    assert post_email(local_api, b"x" * (256 * 1024 + 1)).status_code == 413
    assert post_email(local_api, b"{}", "application/json").status_code == 415
    assert ok(local_api.get("/requests")) == []
