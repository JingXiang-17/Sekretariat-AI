"""Shared exception types and the single JSON error shape for all handlers.

Every error response is: {"error": {"code": "...", "message": "..."}}
"""
from fastapi import Request
from fastapi.responses import JSONResponse


class AppError(Exception):
    status_code = 500
    code = "internal_error"

    def __init__(self, message: str, code: str | None = None):
        self.message = message
        if code:
            self.code = code
        super().__init__(message)


class ParseError(AppError):
    """Encrypted, corrupt or otherwise unreadable file."""
    status_code = 422
    code = "unreadable_document"


class NoExtractableTextError(AppError):
    """Almost no text extracted (likely a scanned PDF; OCR is out of scope)."""
    status_code = 422
    code = "unreadable_document"


class ExtractionError(AppError):
    """LLM extraction failed after retries / validation."""
    status_code = 503
    code = "llm_unavailable"


class NotFoundError(AppError):
    status_code = 404
    code = "not_found"


class InvalidRequestError(AppError):
    status_code = 422
    code = "invalid_request"


class EventNotVerifiedError(AppError):
    """Gate rule (workflow doc §2): audit/generation requires VERIFIED+."""
    status_code = 400
    code = "event_not_verified"


class RateLimitExceededError(AppError):
    status_code = 429
    code = "rate_limited"


class LLMCallCapExceededError(AppError):
    status_code = 429
    code = "rate_limited"


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(
        status_code=status_code,
        content={"error": {"code": code, "message": message}},
    )


async def app_error_handler(_: Request, exc: AppError) -> JSONResponse:
    return error_response(exc.status_code, exc.code, exc.message)


async def catch_all_handler(_: Request, exc: Exception) -> JSONResponse:
    # Log the stack trace server-side; return a generic message.
    import logging

    logging.getLogger("uvicorn.error").exception("Unhandled error")
    return error_response(500, "internal_error", "Something went wrong. Please try again.")
