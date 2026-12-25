import pytest

from app.services.settings_service import SettingsService
from app.services.membership_service import MembershipService


class FakeBot:
    async def get_chat_member(self, chat_id, user_id):
        from types import SimpleNamespace
        return SimpleNamespace(status="member", is_member=True)


@pytest.mark.asyncio
async def test_membership_settings_toggle_and_runtime(session, settings):
    svc = SettingsService(session)
    await svc.set("required_group_id", "-1005762471894")
    await svc.set("membership_check_enabled", "true")
    assert await svc.get_bool("membership_check_enabled") is True

    ms = MembershipService(FakeBot(), session)
    assert await ms.is_enabled() is True
    assert await ms.group_id() == -1005762471894

    # disable
    await svc.set("membership_check_enabled", "false")
    ms2 = MembershipService(FakeBot(), session)
    assert await ms2.is_enabled() is False

    # enable again
    await svc.set("membership_check_enabled", "true")
    assert await SettingsService(session).get_bool("membership_check_enabled") is True