from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError
from starlette.exceptions import HTTPException


class APIError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: list[dict[str, str]] | None = None,
                 retry_after: int | None = None):
        self.status, self.code, self.message = status, code, message
        self.fields = fields or []
        self.retry_after = retry_after


def install_handlers(app):
    @app.exception_handler(APIError)
    async def api_error(_request: Request, error: APIError):
        headers = {"WWW-Authenticate": "Bearer"} if error.status == 401 else {}
        if error.retry_after is not None:
            headers["Retry-After"] = str(error.retry_after)
        return JSONResponse(status_code=error.status, headers=headers, content={
            "error": {"code": error.code, "message": error.message, "fields": error.fields}
        })

    @app.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        # Never echo raw inputs, Pydantic contexts, token values, or notes.
        fields = [{"field": ".".join(str(x) for x in item["loc"][1:]), "code": "invalid_value"}
                  for item in error.errors()]
        return JSONResponse(status_code=422, content={"error": {
            "code": "validation_error", "message": "Invalid request data.", "fields": fields
        }})

    @app.exception_handler(HTTPException)
    async def http_error(_request: Request, error: HTTPException):
        return JSONResponse(status_code=error.status_code, content={"error": {
            "code": "http_error", "message": "Request could not be completed.", "fields": []
        }})

    @app.exception_handler(SQLAlchemyError)
    async def database_error(_request: Request, _error: SQLAlchemyError):
        return JSONResponse(status_code=503, content={"error": {
            "code": "storage_unavailable", "message": "Storage is temporarily unavailable.", "fields": []
        }})
