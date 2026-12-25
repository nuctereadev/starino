import pytest

from app.services.user_service import UserService


@pytest.mark.asyncio
async def test_user_registration_and_referral(session):
    service = UserService(session)
    referrer_result = await service.register(
        telegram_id=100, first_name="Ref", last_name=None, username="referrer", language_code="fa", start_param=None
    )
    referrer = referrer_result.user
    assert referrer_result.created is True
    assert referrer.referral_code

    invited_result = await service.register(
        telegram_id=200, first_name="Invited", last_name=None, username="invited", language_code="fa",
        start_param=f"ref_{referrer.telegram_id}",
    )
    invited = invited_result.user
    assert invited_result.created is True
    assert invited.referred_by_id == referrer.id

    # Self referral is ignored
    same_result = await service.register(
        telegram_id=300, first_name="Self", last_name=None, username="self", language_code="fa",
        start_param=f"ref_{300}",
    )
    same = same_result.user
    assert same_result.created is True
    assert same.referred_by_id is None

    # Duplicate registration returns existing user
    duplicate_result = await service.register(
        telegram_id=200, first_name="Invited", last_name=None, username="invited", language_code="fa"
    )
    duplicate = duplicate_result.user
    assert duplicate_result.created is False
    assert duplicate.id == invited.id


@pytest.mark.asyncio
async def test_phone_registration(session):
    service = UserService(session)
    user = (await service.register(telegram_id=101, first_name="Phone", last_name=None, username=None, language_code=None)).user
    await service.set_phone(user.id, "09121234567")
    refreshed = await service.get_by_id(user.id)
    assert refreshed.phone_number == "+989121234567"
    assert refreshed.verification_level >= 1





