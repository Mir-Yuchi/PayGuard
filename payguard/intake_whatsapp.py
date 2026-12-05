"""Local intake for one received WhatsApp Cloud API text notification."""

from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, ValidationError

from .request import Request
from .workflow import Review, create_request

router = APIRouter()

type SingleItem[T] = Annotated[list[T], Field(min_length=1, max_length=1)]


class WhatsAppText(BaseModel):
    body: str = Field(min_length=1, max_length=8000)


class WhatsAppMessage(BaseModel):
    type: Literal["text"]
    sender: str = Field(alias="from", pattern=r"^\+?[1-9][0-9]{6,14}$")
    text: WhatsAppText


class WhatsAppValue(BaseModel):
    messaging_product: Literal["whatsapp"]
    messages: SingleItem[WhatsAppMessage]


class WhatsAppChange(BaseModel):
    field: Literal["messages"]
    value: WhatsAppValue


class WhatsAppEntry(BaseModel):
    changes: SingleItem[WhatsAppChange]


class WhatsAppWebhook(BaseModel):
    object: Literal["whatsapp_business_account"]
    entry: SingleItem[WhatsAppEntry]


@router.post("/intake/whatsapp", response_model=Review)
def intake_whatsapp(webhook: WhatsAppWebhook):
    message = webhook.entry[0].changes[0].value.messages[0]
    try:
        source = Request(
            channel="whatsapp", sender=message.sender, text=message.text.body
        )
    except ValidationError:
        raise HTTPException(422, "Unsupported WhatsApp message text") from None
    return create_request(source)
