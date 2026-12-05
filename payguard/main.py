from typing import Annotated, Literal

from fastapi import Body, FastAPI
from pydantic import BaseModel, ConfigDict, Field

from .extraction import extract
from .screening import Result, read_register, screen

EXAMPLE = "Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."
SUPPLIER_REQUEST = {"channel": "whatsapp", "sender": "+60 10 000 0202", "text": EXAMPLE}
BOSS_THREAD = (
    "What's the company balance today? — Farid\n"
    "Please transfer RM95,000 to a new payee, Tanjung Demo Trading, "
    "at Demo Bank account 0000 1111 2222."
)
REQUEST_EXAMPLES = {
    "supplier": {
        "summary": "Registered supplier invoice",
        "value": SUPPLIER_REQUEST,
    },
    "owner": {
        "summary": "Unknown WhatsApp number claiming to be Farid",
        "value": {
            "channel": "whatsapp",
            "sender": "+60 10 000 0999",
            "text": BOSS_THREAD,
        },
    },
}


class Request(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"example": SUPPLIER_REQUEST},
    )
    channel: Literal["whatsapp", "email", "sms", "invoice"]
    sender: str | None = Field(default=None, max_length=320)
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")


app = FastAPI(
    title="PayGuard",
    description="Screen a synthetic payment instruction before human approval.",
)


@app.post("/screen", response_model=Result)
def screen_request(
    request: Annotated[Request, Body(openapi_examples=REQUEST_EXAMPLES)],
) -> Result:
    method, fields = extract(request.text, request.channel)
    return screen(request.text, method, fields, read_register(), sender=request.sender)
