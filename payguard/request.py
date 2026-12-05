from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class Request(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    channel: Literal["whatsapp", "email", "sms", "invoice"]
    sender: str | None = Field(default=None, max_length=320)
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")
