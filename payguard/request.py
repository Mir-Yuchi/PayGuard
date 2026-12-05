from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator
from pydantic_core import PydanticCustomError


class Request(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
    )
    channel: Literal["whatsapp", "email", "sms", "invoice"]
    sender: str | None = Field(default=None, max_length=320)
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")

    @field_validator("text", "sender", mode="before")
    @classmethod
    def reject_nul(cls, value):
        # PostgreSQL JSONB cannot store U+0000, even in a valid UTF-8 string.
        if isinstance(value, str) and "\x00" in value:
            raise PydanticCustomError("string_nul", "Text contains a null character")
        return value
