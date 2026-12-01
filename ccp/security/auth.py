"""Service-level role and permission enforcement."""

from __future__ import annotations

from dataclasses import dataclass

from ccp.domain.enums import Permission, Role
from ccp.domain.errors import AuthorizationError, ValidationError


_ROLE_PERMISSIONS: dict[Role, frozenset[Permission]] = {
    Role.MEDICINE_COUNTER_ASSISTANT: frozenset({Permission.INVENTORY_READ}),
    Role.STOCK_MANAGER: frozenset(
        {
            Permission.INVENTORY_READ,
            Permission.INVENTORY_WRITE,
            Permission.ORDER_READ,
            Permission.ORDER_WRITE,
        }
    ),
    Role.FINANCE_MANAGER: frozenset(
        {Permission.INVENTORY_READ, Permission.ORDER_READ}
    ),
    Role.LEAD_PHARMACIST: frozenset({Permission.INVENTORY_READ}),
    Role.SYSTEM_MANAGER: frozenset(Permission),
}


@dataclass(frozen=True, slots=True)
class UserContext:
    user_id: int
    role: Role

    def __post_init__(self) -> None:
        if (
            isinstance(self.user_id, bool)
            or not isinstance(self.user_id, int)
            or self.user_id <= 0
        ):
            raise ValidationError("user id must be a positive integer")
        if not isinstance(self.role, Role):
            raise ValidationError("user role is invalid")

    def has(self, permission: Permission) -> bool:
        return permission in _ROLE_PERMISSIONS[self.role]


class PermissionPolicy:
    """Answers whether a user context has a named permission."""

    def allows(self, context: UserContext, permission: Permission) -> bool:
        return context.has(permission)


class Authorization:
    """Raises a domain error when a protected operation is not allowed."""

    def __init__(self, policy: PermissionPolicy | None = None) -> None:
        self._policy = policy or PermissionPolicy()

    def require(self, context: UserContext, permission: Permission) -> None:
        if not self._policy.allows(context, permission):
            raise AuthorizationError(
                f"role {context.role} does not have permission {permission}"
            )

