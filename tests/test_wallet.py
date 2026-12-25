import pytest

from app.core.exceptions import InsufficientFundsError
from app.services.user_service import UserService
from app.services.wallet_service import WalletService


@pytest.mark.asyncio
async def test_wallet_deposit_and_deduction(session):
    users = UserService(session)
    user = (await users.register(telegram_id=10, first_name="W", last_name=None, username=None, language_code=None)).user
    wallet = WalletService(session)

    mutation = await wallet.credit(
        user.id, 1000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-1",
        description="deposit",
    )
    assert mutation.applied is True
    assert mutation.wallet.main_balance == 1000

    # Idempotent deposit does not double credit
    duplicate = await wallet.credit(
        user.id, 1000,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.DEPOSIT,
        idempotency_key="dep-1",
        description="deposit",
    )
    assert duplicate.applied is False
    assert (await wallet.get(user.id)).main_balance == 1000

    await wallet.debit(
        user.id, 400,
        transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.PURCHASE,
        idempotency_key="buy-1",
        description="purchase",
    )
    assert (await wallet.get(user.id)).main_balance == 600
    balance_before_failed = (await wallet.get(user.id)).main_balance

    with pytest.raises(InsufficientFundsError):
        await wallet.debit(
            user.id, 1000,
            transaction_type=__import__("app.core.enums", fromlist=["WalletTransactionType"]).WalletTransactionType.PURCHASE,
            idempotency_key="buy-2",
            description="purchase",
        )
    assert balance_before_failed == 600




