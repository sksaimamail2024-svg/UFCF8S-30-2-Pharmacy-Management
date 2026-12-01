import pytest

from ccp.domain import AuthorizationError, Permission, Role, ValidationError
from ccp.security import Authorization, UserContext


@pytest.mark.parametrize(
    ("role", "permission", "expected"),
    [
        (Role.STOCK_MANAGER, Permission.INVENTORY_WRITE, True),
        (Role.STOCK_MANAGER, Permission.ORDER_WRITE, True),
        (Role.SYSTEM_MANAGER, Permission.ORDER_WRITE, True),
        (Role.FINANCE_MANAGER, Permission.ORDER_READ, True),
        (Role.FINANCE_MANAGER, Permission.ORDER_WRITE, False),
        (Role.MEDICINE_COUNTER_ASSISTANT, Permission.INVENTORY_READ, True),
        (Role.MEDICINE_COUNTER_ASSISTANT, Permission.INVENTORY_WRITE, False),
        (Role.LEAD_PHARMACIST, Permission.ORDER_READ, False),
    ],
)
def test_role_permission_matrix(
    role: Role, permission: Permission, expected: bool
) -> None:
    context = UserContext(user_id=1, role=role)

    assert context.has(permission) is expected


def test_authorization_rejects_missing_permission() -> None:
    authorization = Authorization()
    context = UserContext(user_id=4, role=Role.FINANCE_MANAGER)

    with pytest.raises(AuthorizationError, match="order.write"):
        authorization.require(context, Permission.ORDER_WRITE)


def test_user_context_rejects_invalid_identifier() -> None:
    with pytest.raises(ValidationError, match="positive integer"):
        UserContext(user_id=0, role=Role.STOCK_MANAGER)

