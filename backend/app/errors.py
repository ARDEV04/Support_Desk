from fastapi import Request
from fastapi.responses import JSONResponse


class DomainError(Exception):
    """A business-rule violation, returned to the client as {"detail", "code"}."""

    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message
        super().__init__(message)


async def domain_error_handler(_request: Request, exc: DomainError) -> JSONResponse:
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.message, "code": exc.code})


def not_found(what: str) -> DomainError:
    return DomainError(404, "not_found", f"{what} not found")
