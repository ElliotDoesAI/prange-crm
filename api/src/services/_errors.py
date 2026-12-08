from __future__ import annotations


class ApplicationError(Exception):
    def __init__(self, detail: str | dict) -> None:
        message = detail if isinstance(detail, str) else str(detail.get("message") or "error")
        super().__init__(message)
        self.detail = detail


class BadRequest(ApplicationError):
    pass


class Unauthorized(ApplicationError):
    pass


class Forbidden(ApplicationError):
    pass


class NotFound(ApplicationError):
    pass


class Conflict(ApplicationError):
    pass


class PayloadTooLarge(ApplicationError):
    pass


class UnsupportedMedia(ApplicationError):
    pass


class InvalidInput(ApplicationError):
    pass


class Locked(ApplicationError):
    pass


class BadGateway(ApplicationError):
    pass


class ServiceUnavailable(ApplicationError):
    pass
