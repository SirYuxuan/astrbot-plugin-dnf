from ..commands import (
    actor_id,
    message_text,
    prevent_default_reply,
    qq_identity_key,
    query_result,
    stop_event_propagation,
)


async def dkp(self, event):
    """绑定联盟个人 ID 或查询本月 DKP。"""
    prevent_default_reply(event)
    stop_event_propagation(event)
    yield await query_result(
        event,
        "DKP",
        self.app.dkp.handle,
        message_text(event),
        qq_identity_key(event),
        actor_id(event),
        error_text="DKP 查询失败，请稍后重试。",
    )


async def dkp_rank(self, event):
    """查询 Infinite Stars Consortium 军团本月 DKP 排行。"""
    prevent_default_reply(event)
    stop_event_propagation(event)
    answer = await self.app.dkp.ranking(message_text(event))
    result = await self.qa_replies.reply(event, "/dkprank", answer)
    if result is not None:
        yield result
