from ..commands import (
    html_card_result,
    message_text,
    prevent_default_reply,
    query_result,
    unified_origin,
)
from ..kb_assessment import session_commentator


async def kb(self, event):
    """按角色、军团或联盟名称查询 zKillboard 战绩。"""
    yield await query_result(event, "KB", self.app.kb.query, message_text(event))


async def kb_info(self, event):
    """按角色名生成公开战力报告图片。"""
    prevent_default_reply(event)
    yield event.plain_result("正在查询角色战力数据，请稍候……")
    yield await html_card_result(
        event,
        "KB 角色战力",
        self.app.kb.query_info,
        message_text(event),
        commentator=session_commentator(self.context, unified_origin(event)),
        html_renderer=self.html_render,
    )


async def kb_kills(self, event):
    """按角色名获取最近一次击杀并渲染战报图片。"""
    prevent_default_reply(event)
    yield event.plain_result("正在查询击毁数据，请稍候……")
    yield await html_card_result(
        event,
        "KB 最近击杀",
        self.app.kb.query_recent,
        message_text(event),
        "kills",
        html_renderer=self.html_render,
    )


async def kb_losses(self, event):
    """按角色名获取最近一次损失并渲染战报图片。"""
    prevent_default_reply(event)
    yield event.plain_result("正在查询损失数据，请稍候……")
    yield await html_card_result(
        event,
        "KB 最近损失",
        self.app.kb.query_recent,
        message_text(event),
        "losses",
        html_renderer=self.html_render,
    )
