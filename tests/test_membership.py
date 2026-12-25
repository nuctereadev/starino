import time
from types import SimpleNamespace

import pytest

from app.services.membership_service import MembershipService


class FakeBot:
    def __init__(self, status="member"):
        self.status = status
        self.calls = 0

    async def get_chat_member(self, chat_id, user_id):
        self.calls += 1
        return SimpleNamespace(status=self.status, is_member=True)


@pytest.mark.asyncio
async def test_membership_success_and_failure(settings):
    bot = FakeBot("member")
    service = MembershipService(bot)
    # enable via settings object (env fallback)
    settings.membership_check_enabled = True
    settings.required_group_id = "123"
    # monkeypatch get_settings used by service? service uses get_settings; set env not needed because settings fixture patched? We'll force by attributes on returned settings.
    # Directly override _setting by monkeypatching? Simpler: set service session None and patch get_settings.
    import app.services.membership_service as ms

    ms.get_settings = lambda: settings
    assert await service.is_member(1) is True
    # cache hit
    calls_before = bot.calls
    assert await service.is_member(1) is True
    assert bot.calls == calls_before

    bot2 = FakeBot("left")
    service2 = MembershipService(bot2)
    ms.get_settings = lambda: settings
    from app.services.membership_service import _MEMBERSHIP_CACHE

    _MEMBERSHIP_CACHE.clear()
    assert await service2.is_member(2) is False


@pytest.mark.asyncio
async def test_membership_api_error(settings):
    class ErrorBot:
        async def get_chat_member(self, chat_id, user_id):
            raise Exception("api error")

    settings.membership_check_enabled = True
    settings.required_group_id = "123"
    import app.services.membership_service as ms

    ms.get_settings = lambda: settings
    service = MembershipService(ErrorBot())
    assert await service.is_member(3) is False