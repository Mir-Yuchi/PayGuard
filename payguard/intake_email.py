from email import policy
from email.errors import MessageError
from email.parser import BytesParser

from fastapi import APIRouter, HTTPException
from starlette.concurrency import run_in_threadpool
from starlette.requests import Request as HTTPRequest

from .request import Request
from .workflow import Review, create_request

router = APIRouter()
MAX_EMAIL_BYTES = 256 * 1024


def email_source(raw: bytes) -> Request:
    try:
        message = BytesParser(policy=policy.strict).parsebytes(raw)
        senders = message.get_all("From", [])
        if len(senders) != 1 or senders[0].defects or len(senders[0].addresses) != 1:
            raise ValueError("Expected one From mailbox")
        address = senders[0].addresses[0]
        if not address.username or not address.domain:
            raise ValueError("Incomplete From mailbox")
        body = message.get_body(preferencelist=("plain",))
        if body is None or body.get_filename() is not None:
            raise ValueError("Missing inline plain-text body")
        return Request(
            channel="email",
            sender=address.addr_spec,
            text=body.get_content(errors="strict"),
        )
    except (ValueError, LookupError, MessageError, RecursionError):
        raise HTTPException(
            422, "Provide a valid .eml with one From mailbox and a plain-text body."
        ) from None


@router.post(
    "/intake/email",
    response_model=Review,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "message/rfc822": {"schema": {"type": "string", "format": "binary"}}
            },
        }
    },
)
async def intake_email(request: HTTPRequest):
    media_type = (
        request.headers.get("content-type", "").partition(";")[0].strip().lower()
    )
    if media_type not in {"message/rfc822", "application/octet-stream"}:
        raise HTTPException(
            415, "Send raw .eml bytes with Content-Type: message/rfc822."
        )
    raw = bytearray()
    async for chunk in request.stream():
        if len(raw) + len(chunk) > MAX_EMAIL_BYTES:
            raise HTTPException(413, "The .eml exceeds 256 KiB.")
        raw.extend(chunk)
    source = email_source(bytes(raw))
    return await run_in_threadpool(create_request, source)
