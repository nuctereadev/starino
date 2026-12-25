import pytest

from app.services.support_service import SupportService
from app.services.user_service import UserService


@pytest.mark.asyncio
async def test_support_ticket_lifecycle(session):
    users = UserService(session)
    user = (await users.register(telegram_id=70, first_name="Sup", last_name=None, username="sup", language_code=None)).user
    support = SupportService(session)
    thread = await support.create_ticket(user.id, "Help", "Need help")
    assert thread.ticket.status.value == "open"
    # user can reply
    await support.add_user_message(thread.ticket.id, user.id, "more info")
    # admin reply
    await support.admin_reply(thread.ticket.id, admin_id=None, admin_telegram_id=999, text="we are on it")
    # close
    await support.close(thread.ticket.id, admin_id=None)
    closed = await support.get_mine(thread.ticket.id, user.id)
    assert closed.ticket.status.value == "closed"
    # user cannot reply to closed
    with pytest.raises(Exception):
        await support.add_user_message(thread.ticket.id, user.id, "reopen")




