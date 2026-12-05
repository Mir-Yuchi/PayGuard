import os
from collections.abc import Callable
from ipaddress import ip_address
from typing import Annotated

from fastapi import APIRouter, Body, Depends, FastAPI, HTTPException
from fastapi import Request as HTTPRequest
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .autonomy import apply_mode, observe_model_result
from .autonomy import router as autonomy_router
from .database import transaction
from .evaluation import router as evaluation_router
from .extraction import extract
from .import_csv import router as csv_import_router
from .intake_email import router as email_intake_router
from .intake_whatsapp import router as whatsapp_intake_router
from .owner_budget import apply_owner_budget
from .request import Request
from .screening import Result, apply_split, screen
from .workflow import demo_router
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


screen_router = APIRouter()


async def request_validation_error(request, exc: RequestValidationError):
    if not any(
        error["type"] in {"string_unicode", "string_nul"} for error in exc.errors()
    ):
        try:
            return await request_validation_exception_handler(request, exc)
        except UnicodeError:
            # Invalid strings in extra fields, keys or raw bytes may surface only
            # when FastAPI serializes its validation details.
            pass
    return JSONResponse(
        status_code=422, content={"detail": "Request contains unsupported text."}
    )


def screen_in_workspace(request, method, fields):
    try:
        with transaction() as store:
            if method == "model":
                observe_model_result(store, success=fields is not None)
            result = screen(
                request.text,
                method,
                fields,
                store.register,
                sender=request.sender,
                include_message_split=False,
            )
            apply_split(store, request, fields, result)
            apply_owner_budget(store, result)
            return apply_mode(result, store)
    except HTTPException as error:
        if error.status_code != 503:
            raise
        return screen(request.text, method, fields, None, sender=request.sender)


def screening_backend():
    return screen_in_workspace


@screen_router.post("/screen", response_model=Result)
def screen_request(
    request: Annotated[Request, Body(openapi_examples=REQUEST_EXAMPLES)],
    check: Annotated[Callable, Depends(screening_backend)],
) -> Result:
    method, fields = extract(request.text, request.channel)
    return check(request, method, fields)


def require_local_peer(request: HTTPRequest):
    try:
        if request.client and ip_address(request.client.host).is_loopback:
            return
    except ValueError:
        pass
    raise HTTPException(403, "Demo integrations require a loopback connection")


def create_app() -> FastAPI:
    app = FastAPI(
        title="PayGuard",
        description="Screen a synthetic payment instruction before human approval.",
    )
    app.state.demo = os.getenv("PAYGUARD_DEMO") == "1"
    app.add_middleware(
        TrustedHostMiddleware,
        allowed_hosts=["127.0.0.1", "localhost"],
        www_redirect=False,
    )
    app.add_exception_handler(RequestValidationError, request_validation_error)
    app.include_router(screen_router)
    app.include_router(workflow_router)
    app.include_router(autonomy_router)
    app.include_router(evaluation_router)
    if app.state.demo:
        app.include_router(demo_router)
        for router in (whatsapp_intake_router, email_intake_router, csv_import_router):
            app.include_router(router, dependencies=[Depends(require_local_peer)])
    return app


app = create_app()
