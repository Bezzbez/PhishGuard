"""Problems a service reports. The API turns them into responses."""


class ServiceError(Exception):
    """The message is safe to show to the user."""

    status = 400
    code = "invalid"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class SignInRequiredError(ServiceError):
    status, code = 401, "sign_in_required"


class ForbiddenError(ServiceError):
    status, code = 403, "forbidden"


class SecondStepRequiredError(ServiceError):
    status, code = 403, "second_step_required"


class NotFoundError(ServiceError):
    status, code = 404, "not_found"


class ConflictError(ServiceError):
    status, code = 409, "conflict"


class TooManyAttemptsError(ServiceError):
    status, code = 429, "too_many_attempts"

    def __init__(self, message: str, retry_after: int) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class InvalidError(ServiceError):
    status, code = 422, "invalid_request"
