"""Expected business-layer exceptions."""


class DomainError(Exception):
    """Base class for errors that can be shown safely to the user."""


class ValidationError(DomainError):
    """Raised when domain data violates an invariant."""


class InvalidTransitionError(DomainError):
    """Raised when an order status change is not permitted."""


class AuthorizationError(DomainError):
    """Raised when the current user lacks a required permission."""


class NotFoundError(DomainError):
    """Raised when a requested business record does not exist."""


class ConflictError(DomainError):
    """Raised when valid input conflicts with an existing record."""

