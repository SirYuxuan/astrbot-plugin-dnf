from ..commands import (
    actor_id,
    prevent_default_reply,
    resolve_qq,
    stop_event_propagation,
    unified_origin,
)
from ..weknora import (
    can_reset,
    conversation_key,
    conversation_title,
    group_id,
    group_question,
    should_forward,
    slash_query,
)


async def weknora_fallback(self, event):
    if not self.app.weknora.enabled:
        return
    query = slash_query(event)
    if query is None or not should_forward(event, query, type(self).weknora_fallback):
        return
    key = (unified_origin(event), actor_id(event))
    if key in self.app.fitting.sessions or key in self.app.fitting.pending:
        return
    prevent_default_reply(event)
    stop_event_propagation(event)
    qq = resolve_qq(event, self.qq_identity.bindings(self._qq_bindings))
    answer = await self.app.weknora.ask(
        group_question(event, query, qq),
        conversation_key(event),
        conversation_title(event, qq),
    )
    result = await self.qa_replies.reply(event, "/agent", answer)
    if result is not None:
        yield result


async def weknora_reset(self, event):
    """Start a fresh Agent conversation for this user in this origin."""
    if not self.app.weknora.enabled:
        return
    prevent_default_reply(event)
    stop_event_propagation(event)
    if not can_reset(event):
        yield event.plain_result("只有群主、群管理员或机器人管理员可以重置本群 Agent 会话。")
        return
    result = await self.app.weknora.reset(conversation_key(event))
    if group_id(event) and result.startswith("已开始"):
        result = "已重置本群 Agent 会话，下一条 /问题将开始新对话。"
    yield event.plain_result(result)
