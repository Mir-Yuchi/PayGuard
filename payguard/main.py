from collections.abc import Callable
from typing import Annotated

from fastapi import Body, Depends, FastAPI, HTTPException

from .autonomy import apply_mode, observe_outage
from .autonomy import router as autonomy_router
from .database import transaction
from .extraction import extract
from .request import Request
from .screening import Result, apply_split, screen
from .workflow import router as workflow_router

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


app = FastAPI(
    title="PayGuard",
    description="Screen a synthetic payment instruction before human approval.",
)


def screen_in_workspace(request, method, fields):
    try:
        with transaction() as store:
            if method == "model" and fields is None:
                observe_outage(store)
            result = screen(
                request.text,
                method,
                fields,
                store.register,
                sender=request.sender,
                include_message_split=False,
            )
            apply_split(store, request, fields, result)
            return apply_mode(result, store)
    except HTTPException as error:
        if error.status_code != 503:
            raise
        return screen(request.text, method, fields, None, sender=request.sender)


def screening_backend():
    return screen_in_workspace


@app.post("/screen", response_model=Result)
def screen_request(
    request: Annotated[Request, Body(openapi_examples=REQUEST_EXAMPLES)],
    check: Annotated[Callable, Depends(screening_backend)],
) -> Result:
    method, fields = extract(request.text, request.channel)
    return check(request, method, fields)


app.include_router(workflow_router)
app.include_router(autonomy_router)
