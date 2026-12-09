from ....features.rat.client import EVE_BINDING_HINT
from ..commands import (
    actor_id,
    html_card_result,
    is_admin_event,
    message_text,
    platform_name,
    prevent_default_reply,
    qq_query_result,
    query_result,
    stop_event_propagation,
    unified_origin,
)


async def rat(self, event):
    """使用发送者 QQ 查询 RAT 接口。"""
    yield await qq_query_result(
        event,
        "rat",
        self.app.rat.query,
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
        error_text=EVE_BINDING_HINT,
    )


async def info(self, event):
    """使用发送者 QQ 查询绑定的 EVE 用户信息。"""
    yield await qq_query_result(
        event,
        "info",
        self.app.info.query,
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
        error_text=EVE_BINDING_HINT,
    )


async def lp(self, event):
    """查询绑定 EVE 角色的 LP 收益统计，可指定角色名。"""
    yield await qq_query_result(
        event,
        "LP收益",
        self.app.lp.query,
        message_text(event),
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
        error_text=EVE_BINDING_HINT,
    )


async def fitting(self, event):
    """仅在 QQ 私聊中分步导入 EVE 配置。"""
    prevent_default_reply(event)
    stop_event_propagation(event)
    text = await self.app.fitting.handle(
        unified_origin(event),
        actor_id(event),
        message_text(event),
        is_private=(
            getattr(event.get_message_type(), "name", "") == "FRIEND_MESSAGE"
            and platform_name(event) == "aiocqhttp"
        ),
        start=True,
    )
    yield event.plain_result(text)


async def fitting_input(self, event):
    """优先接收进行中的私聊输入，防止被默认聊天消耗。"""
    text = message_text(event)
    if text in {"/fitt", "fitt"} or platform_name(event) != "aiocqhttp":
        return
    # 在请求前标记事件，避免导入期间被其他插件或默认 LLM 处理。
    key = (unified_origin(event), actor_id(event))
    active = key in self.app.fitting.sessions or key in self.app.fitting.pending
    if active and (not text.startswith("/") or text == "/cancel"):
        prevent_default_reply(event)
        stop_event_propagation(event)
    reply = await self.app.fitting.handle(
        *key,
        text,
        is_private=True,
    )
    if reply is not None:
        prevent_default_reply(event)
        stop_event_propagation(event)
        yield event.plain_result(reply)


async def translate(self, event):
    """翻译 EVE 中文或英文名称。"""
    prevent_default_reply(event)
    yield await query_result(event, "EVE 名称翻译", self.app.translate.query, message_text(event))


async def navigation(self, event):
    """为当前 QQ 绑定的 EVE 角色设置目的地航点。"""
    yield await qq_query_result(
        event,
        "EVE 导航",
        self.app.navigation.query,
        message_text(event),
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
    )


async def navigation_security_agents(self, event):
    """为绑定的全部角色或指定角色设置安全代理。"""
    yield await qq_query_result(
        event,
        "EVE 安全代理",
        self.app.navigation.security_agents,
        message_text(event),
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
    )


async def where(self, event):
    """按发送者 QQ 搜索已同步的 EVE 资产。"""
    yield await qq_query_result(
        event,
        "资产位置",
        self.app.where.query,
        message_text(event),
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
    )


async def fleet(self, event):
    """使用 QQ 绑定的主角色发送舰队邀请。"""
    yield await qq_query_result(
        event,
        "舰队邀请",
        self.app.fleet.query,
        message_text(event),
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
    )


async def timer(self, event):
    """计算指定时长后的 EVE 时间和北京时间。"""
    yield await query_result(event, "timer", self.app.timer.query, message_text(event))


async def ship(self, event):
    """查询 EVE 舰船槽位和加成，并返回图片卡片。"""
    prevent_default_reply(event)
    yield await html_card_result(
        event,
        "舰船资料",
        self.app.ship.query,
        message_text(event),
        html_renderer=self.html_render,
    )


async def ship_training(self, event):
    """查询发送者绑定角色驾驶舰船所需的立即训练时间。"""
    prevent_default_reply(event)
    yield await qq_query_result(
        event,
        "舰船训练",
        self.app.ship_training.query,
        message_text(event),
        qq_bindings=self.qq_identity.bindings(self._qq_bindings),
        error_text=EVE_BINDING_HINT,
    )


async def eve_market(self, event):
    """查询 EVE Tranquility 吉他市场；jt 为同义命令。"""
    prevent_default_reply(event)
    yield await query_result(
        event,
        "EVE 市场",
        self.app.eve.handle,
        message_text(event),
        is_admin=is_admin_event(event),
        actor=actor_id(event),
    )


async def eve_collection(self, event):
    """按物品和数量查询 EVE 市场单价及最低卖价合计。"""
    prevent_default_reply(event)
    yield await query_result(
        event,
        "EVE 合计",
        self.app.eve.handle_collection,
        message_text(event),
    )
