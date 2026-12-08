from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

_CODES = {
    400: "BAD_REQUEST",
    401: "UNAUTHORIZED",
    403: "FORBIDDEN",
    404: "NOT_FOUND",
    409: "CONFLICT",
    429: "RATE_LIMITED",
    503: "SERVICE_UNAVAILABLE",
}


def _clean(text: str) -> str:
    """Make any text safe to put in JSON (lone surrogates become '?')."""
    return text.encode("utf-8", errors="replace").decode("utf-8")


async def http_error_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    """Every HTTP error uses the contract format: {"error": {"code", "message"}}."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": _CODES.get(exc.status_code, "ERROR"),
                "message": _clean(str(exc.detail)),
            }
        },
        headers=exc.headers,
    )


async def validation_error_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """422 responses name the bad fields but NEVER echo what the client sent
    (FastAPI's default includes the rejected value, which could be a password)."""
    fields = []
    for error in exc.errors():
        location = ".".join(str(part) for part in error["loc"] if part != "body")
        fields.append({"field": _clean(location), "message": _clean(str(error["msg"]))})
    message = "; ".join(f"{f['field']}: {f['message']}" if f["field"] else f["message"] for f in fields)
    return JSONResponse(
        status_code=422,
        content={"error": {"code": "VALIDATION_ERROR", "message": message[:500], "fields": fields}},
    )