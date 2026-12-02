from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def _describe(err: dict) -> dict:
    err_type = err.get("type", "")
    if err_type == "json_invalid":
        return {"field": "body", "message": "Request body is not valid JSON"}

    loc = [str(p) for p in err.get("loc", ()) if p != "body" and not isinstance(p, int)]
    field = ".".join(loc) or "body"
    msg = err.get("msg", "Invalid value")
    msg = msg.removeprefix("Value error, ")  # strip Pydantic's wrapper prefix
    return {"field": field, "message": msg}


async def validation_error_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=400,
        content={
            "error": "invalid_request",
            "message": "Request validation failed",
            "details": [_describe(e) for e in exc.errors()],
        },
    )

class ApiError(Exception):
    """Raise for expected client errors that should use our JSON error shape."""

    def __init__(
        self, status_code: int, error: str, message: str, details: list[dict[str, str]] | None = None
    ):
        super().__init__(message)
        self.status_code = status_code
        self.error = error
        self.message = message
        self.details = details


async def api_error_handler(_request: Request, exc: ApiError):
    content: dict = {"error": exc.error, "message": exc.message}
    if exc.details:
        content["details"] = exc.details
    return JSONResponse(status_code=exc.status_code, content=content)