from ..commands import (
    actor_id,
    is_admin_event,
    message_text,
    prevent_default_reply,
    qq_identity_key,
    query_result,
    resolve_qq,
    stop_event_propagation,
    unified_origin,
)


async def configuration_command(self, event):
    prevent_default_reply(event)
    stop_event_propagation(event)
    if not is_admin_event(event):
        yield event.plain_result("只有机器人管理员可以查看或重载配置。")
        return
    text = message_text(event).strip().split()
    if len(text) == 2 and text[1].casefold() == "reload":
        yield event.plain_result(await self.configuration.reload())
    elif len(text) == 1 or (len(text) == 2 and text[1].casefold() == "status"):
        cfg = self.configuration
        state = "已启用" if cfg.enabled else "未启用"
        yield event.plain_result(
            f"Nacos：{state}\n配置版本：{cfg.version or '本地配置'}\n"
            f"状态：{cfg.last_error or '正常'}"
        )
    else:
        yield event.plain_result("用法：/config status 或 /config reload")


async def hash_command(self, event):
    """Compatibility entry point for deployments that use # as prefix."""
    text = message_text(event)
    if not text:
        return
    command = text.split(maxsplit=1)[0].removeprefix("/")
    target_name = self._HASH_COMMANDS.get(command.casefold())
    if target_name is None:
        return
    prevent_default_reply(event)
    target = getattr(self, target_name)
    async for result in target(event):
        yield result


async def qa_add(self, event):
    """添加或更新自定义问答：/add .xx 解答内容，支持 Markdown。"""
    prevent_default_reply(event)
    stop_event_propagation(event)
    yield await query_result(event, "问答保存", self.app.qa.add, message_text(event))


async def qa_answer(self, event):
    """精确匹配已保存的问题，未命中时不干预其他消息。"""
    key = (unified_origin(event), actor_id(event))
    if key in self.app.fitting.sessions or key in self.app.fitting.pending:
        return
    answer = self.app.qa.answer(message_text(event))
    if answer is not None:
        prevent_default_reply(event)
        stop_event_propagation(event)
        result = await self.qa_replies.reply(event, message_text(event), answer)
        if result is not None:
            yield result


async def help(self, event):
    """显示烟雨机器人插件指令帮助。"""
    prevent_default_reply(event)
    stop_event_propagation(event)
    yield await query_result(event, "帮助", self.app.help.query)


async def status(self, event):
    """查询 EVE Tranquility 服务器状态和在线人数。"""
    yield await query_result(event, "EVE 状态", self.app.eve_dt.query)


async def dnf_gold_ratio(self, event):
    """查询 DNF 金币比例。"""
    yield await query_result(event, "金币比例", self.app.gold.query)


async def oil_price(self, event):
    """查询油价或计算行驶成本：油价 河南 92 8 500。"""
    yield await query_result(event, "油价", self.app.oil.query, message_text(event))


async def egg_price(self, event):
    """查询蛋价：蛋价 平舆 / 蛋价 平舆 20260911。"""
    yield await query_result(event, "蛋价", self.app.egg.query, message_text(event))


async def bind_qq(self, event):
    """为当前平台账号保存用户填写的 QQ。"""
    prevent_default_reply(event)
    yield await query_result(
        event,
        "QQ 绑定",
        self.qq_identity.bind,
        message_text(event),
        qq_identity_key(event),
        actor_id(event),
        self._qq_bindings,
        direct_qq=resolve_qq(event, ()),
        error_text="QQ 绑定保存失败，请稍后重试。",
    )


async def qq_id(self, event):
    """显示当前平台的账号映射键，不允许用户自行声明 QQ 身份。"""
    prevent_default_reply(event)
    yield event.plain_result(
        f"当前账号绑定标识：{qq_identity_key(event)}\n"
        "请联系管理员核实 QQ，并在 qq_identity.bindings 中配置：\n"
        f"{qq_identity_key(event)}=你的QQ号"
    )
