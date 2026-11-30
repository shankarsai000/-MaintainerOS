"""Centralized domain exceptions and FastAPI exception handlers."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse

from app.core.logging import get_logger

logger = get_logger(__name__)


class MaintainerOSException(Exception):
    """Base application exception with safe public error message."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "application_error",
    ) -> None:
        self.message = message
        self.status_code = status_code
        self.error_code = error_code
        super().__init__(message)


class ResourceNotFoundError(MaintainerOSException):
    def __init__(self, resource: str, identifier: str) -> None:
        super().__init__(
            message=f"{resource} '{identifier}' was not found.",
            status_code=status.HTTP_404_NOT_FOUND,
            error_code="not_found",
        )


class AuthenticationError(MaintainerOSException):
    def __init__(self, message: str = "Authentication required or invalid credentials.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_401_UNAUTHORIZED,
            error_code="unauthorized",
        )


class AuthorizationError(MaintainerOSException):
    def __init__(self, message: str = "You do not have permission to access this resource.") -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_403_FORBIDDEN,
            error_code="forbidden",
        )


class ExternalIntegrationError(MaintainerOSException):
    def __init__(self, message: str, status_code: int = status.HTTP_502_BAD_GATEWAY) -> None:
        super().__init__(
            message=message,
            status_code=status_code,
            error_code="external_integration_error",
        )


class ValidationDomainError(MaintainerOSException):
    def __init__(self, message: str) -> None:
        super().__init__(
            message=message,
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            error_code="validation_error",
        )


class ModelUnavailableError(MaintainerOSException):
    def __init__(self, model_name: str) -> None:
        super().__init__(
            message=f"No active production model artifact is registered for '{model_name}'. Train and promote a model first.",
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            error_code="model_unavailable",
        )


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(MaintainerOSException)
    async def handle_domain_exception(request: Request, exc: MaintainerOSException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": exc.error_code,
                "message": exc.message,
                "path": request.url.path,
            },
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_exception(request: Request, exc: Exception) -> JSONResponse:
        logger.exception("Unhandled server exception at %s", request.url.path, exc_info=exc)
        return JSONResponse(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            content={
                "error": "internal_server_error",
                "message": "An unexpected internal error occurred. Check server logs for details.",
                "path": request.url.path,
            },
        )
