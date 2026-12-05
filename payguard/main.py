from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel, ConfigDict, Field

from .extraction import extract
from .screening import Result, read_register, screen

EXAMPLE = "Please pay Meranti Office Supply RM4,800 for INV-1048 to Maybank account 0012 3400 7841."


class Request(BaseModel):
    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={"example": {"channel": "whatsapp", "text": EXAMPLE}},
    )
    channel: Literal["whatsapp", "email", "sms", "invoice"]
    text: str = Field(min_length=1, max_length=8000, pattern=r"\S")


app = FastAPI(
    title="PayGuard",
    description="Screen a synthetic payment instruction before human approval.",
)


@app.post("/screen", response_model=Result)
def screen_request(request: Request) -> Result:
    method, fields = extract(request.text, request.channel)
    return screen(request.text, method, fields, read_register())
