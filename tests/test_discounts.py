import pytest
from decimal import Decimal

from app.core.enums import DiscountKind
from app.services.discount_service import DiscountService
from app.services.user_service import UserService


@pytest.mark.asyncio
async def test_discount_percent_and_fixed(session):
    users = UserService(session)
    user = (await users.register(telegram_id=30, first_name="D", last_name=None, username="d", language_code=None)).user
    svc = DiscountService(session)
    code = await svc.create_code(kind=DiscountKind.PERCENT, percent=Decimal("10"), max_discount_amount=100)
    assert code.code
    calc = await svc.calculate(code.code, user_id=user.id, subtotal=500, category_id=None)
    assert calc.amount == 50  # 10% of 500 capped at 100

    code2 = await svc.create_code(kind=DiscountKind.FIXED, amount=30)
    calc2 = await svc.calculate(code2.code, user_id=user.id, subtotal=100, category_id=None)
    assert calc2.amount == 30


@pytest.mark.asyncio
async def test_discount_usage_limit(session):
    users = UserService(session)
    user = (await users.register(telegram_id=31, first_name="D2", last_name=None, username="d2", language_code=None)).user
    svc = DiscountService(session)
    code = await svc.create_code(kind=DiscountKind.PERCENT, percent=Decimal("5"), usage_limit=1, per_user_limit=1)
    await svc.reserve(code.code, user_id=user.id, subtotal=200, category_id=None, order_id=999)
    with pytest.raises(Exception):
        await svc.reserve(code.code, user_id=user.id, subtotal=200, category_id=None, order_id=1000)
    await svc.release_for_order(999)
    # after release, usage count restored
    calc = await svc.calculate(code.code, user_id=user.id, subtotal=200, category_id=None)
    assert calc.amount > 0




