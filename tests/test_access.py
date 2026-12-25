import pytest

from app.core.exceptions import PermissionDeniedError
from app.services.admin_service import AdminService
from app.services.user_service import UserService


@pytest.mark.asyncio
async def test_admin_access_control(session, settings):
    users = UserService(session)
    user = (await users.register(telegram_id=50, first_name="U", last_name=None, username="u", language_code=None)).user
    admin_service = AdminService(session, settings)
    # Non-admin cannot resolve
    assert await admin_service.resolve(50) is None
    # Permission check raises
    with pytest.raises(PermissionDeniedError):
        admin_service.require(None, "dashboard.view")
    # Env admin if configured
    settings.admin_telegram_ids = str(999)
    ident = await admin_service.resolve(999)
    assert ident is not None
    assert ident.role.value == "superadmin"




