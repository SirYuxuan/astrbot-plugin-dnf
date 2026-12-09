"""使用最小框架替身验证入口，不需要安装或启动 AstrBot。"""

import importlib
import importlib.util
import logging
import sys
import tempfile
import unittest
from pathlib import Path
from types import ModuleType, SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from plugin.adapters.astrbot.notifications import AstrBotGroupNotifier
from plugin.core.config import PluginConfig


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def test_notifier_resolves_configured_platform(self):
        class MessageChain:
            def __init__(self):
                self.chain = []
            def message(self, text):
                self.chain.append(("text", text))
                return self
        context = SimpleNamespace(
            platform_manager=SimpleNamespace(get_insts=lambda: [SimpleNamespace(
                meta=lambda: SimpleNamespace(name="aiocqhttp", id="onebot-1"),
            )]), send_message=AsyncMock(return_value=True),
        )
        event_module = ModuleType("astrbot.api.event")
        event_module.MessageChain = MessageChain
        api_module = ModuleType("astrbot.api")
        api_module.message_components = SimpleNamespace(
            Json=lambda data: ("json", data),
            Image=SimpleNamespace(fromFileSystem=lambda p: ("file", p), fromURL=lambda p: ("url", p)),
        )
        notifier = AstrBotGroupNotifier(context, PluginConfig())
        with patch.dict(sys.modules, {"astrbot.api": api_module, "astrbot.api.event": event_module}):
            self.assertTrue(await notifier.send_group(123, "群消息"))
            self.assertEqual(context.send_message.await_args.args[0], "onebot-1:GroupMessage:123")
            self.assertTrue(await notifier.send_private(456, "个人消息"))
            self.assertEqual(context.send_message.await_args.args[0], "onebot-1:FriendMessage:456")
            self.assertTrue(await notifier.send_private_image(456, "/tmp/kb.png"))
            self.assertEqual(context.send_message.await_args.args[1].chain, [("file", "/tmp/kb.png")])
            self.assertTrue(await notifier.send_session_card("kook-1:GroupMessage:channel", {"type": "card"}))
            self.assertEqual(context.send_message.await_args.args[0], "kook-1:GroupMessage:channel")
            self.assertTrue(await notifier.send_session("official:GroupMessage:OPENID", "DT"))
            self.assertEqual(context.send_message.await_args.args[0], "official:GroupMessage:OPENID")
            context.platform_manager.get_insts = lambda: []
            self.assertFalse(await notifier.send_group(123, "没有平台"))
            official = AstrBotGroupNotifier(context, PluginConfig({"platform": {"name": "qq_official"}}))
            self.assertFalse(await official.send_private(123456, "不能猜测 OpenID"))

    async def test_entrypoint_commands_and_lifecycle(self):
        with tempfile.TemporaryDirectory() as directory:
            modules = {
                name: ModuleType(name)
                for name in (
                    "astrbot",
                    "astrbot.api",
                    "astrbot.api.event",
                    "astrbot.api.star",
                    "astrbot.api.message_components",
                )
            }
            modules["astrbot.api"].logger = logging.getLogger("test.astrbot")
            commands = []

            def command(name, **kwargs):
                commands.append(name)
                def check(function):
                    self.assertEqual(function.__module__, f"{package_name}.main")
                    self.assertTrue(function.__qualname__.startswith("DNF_Plugin."))
                    return function
                return check

            def regex(pattern):
                commands.append(pattern)
                return lambda function: function

            class Star:
                def __init__(self, context):
                    self.context = context

                async def html_render(self, template, data, return_url=True, options=None):
                    return "https://example.test/chart.png"

            modules["astrbot.api.event"].filter = SimpleNamespace(
                command=command,
                regex=regex,
                event_message_type=lambda *args, **kwargs: lambda function: function,
                EventMessageType=SimpleNamespace(PRIVATE_MESSAGE="private", ALL="all"),
            )
            modules["astrbot.api.message_components"].Plain = lambda text: ("text", text)
            modules["astrbot.api.message_components"].Image = SimpleNamespace(
                fromFileSystem=lambda path: ("image-file", path),
                fromURL=lambda url: ("image-url", url),
            )
            modules["astrbot.api.message_components"].Json = lambda data: ("json", data)
            star_module = modules["astrbot.api.star"]
            star_module.Context = object
            star_module.Star = Star
            star_module.StarTools = SimpleNamespace(get_data_dir=lambda name: Path(directory))
            star_module.register = lambda *args: lambda cls: cls
            root = Path(__file__).parents[1]
            package_name = "_test_plugin_entry"
            spec = importlib.util.spec_from_file_location(
                package_name, root / "__init__.py", submodule_search_locations=[str(root)]
            )
            package = importlib.util.module_from_spec(spec)
            modules[package_name] = package
            try:
                with patch.dict(sys.modules, modules):
                    module = importlib.import_module(f"{package_name}.main")
                    plugin = module.DNF_Plugin(
                        SimpleNamespace(),
                        {
                            name: {"monitor_enabled": False}
                            for name in ("gold", "oil", "egg", "eve_dt", "kb_watch")
                        },
                    )
                    self.assertEqual(
                        commands,
                        [
                            "config",
                            r"^\s*#(?:config|add|help|status|金币比例|油价|蛋价|rat|subrat|info|lp|(?i:dkp|dkprank)|qqid|bind|fitt|tr|nav|navrs|where|fleet|timer|ship|舰船|train|kb|kbinfo|kbk|kbl|subkb|suballkb|jita|jt|col)(?:\s|$)",
                            "add",
                            r"^\s*\.",
                            "help",
                            "status",
                            "金币比例",
                            "油价",
                            "蛋价",
                            "rat",
                            "subrat",
                            "info",
                            "lp",
                            "dkp",
                            "dkprank",
                            "bind",
                            "qqid",
                            "fitt",
                            "tr",
                            "nav",
                            "navrs",
                            "where",
                            "fleet",
                            "timer",
                            "ship",
                            "train",
                            "kb",
                            "kbinfo",
                            "kbk",
                            "kbl",
                            "subkb",
                            "suballkb",
                            "jita",
                            "col",
                            "new",
                        ],
                    )
                    await plugin.initialize()
                    await plugin.initialize()
                    config_event = SimpleNamespace(
                        message_str="/config reload", role="member", plain_result=lambda t: t,
                    )
                    with patch.object(plugin.configuration, "reload", new=AsyncMock()) as reload:
                        replies = [x async for x in plugin.configuration_command(config_event)]
                        self.assertIn("只有机器人管理员", replies[0])
                        reload.assert_not_awaited()
                        config_event.role = "admin"
                        reload.return_value = "配置已加载"
                        self.assertEqual(
                            [x async for x in plugin.configuration_command(config_event)], ["配置已加载"]
                        )
                        reload.assert_awaited_once()
                    hash_event = SimpleNamespace(
                        message_str="#rat",
                        plain_result=lambda text: text,
                        get_sender_id=lambda: "12345678",
                        should_call_llm=Mock(),
                    )
                    with patch.object(
                        plugin.app.rat, "query", new=AsyncMock(return_value="RAT 报告")
                    ):
                        self.assertEqual(
                            [x async for x in plugin.hash_command(hash_event)], ["RAT 报告"]
                        )
                    official_event = SimpleNamespace(
                        message_str="#rat",
                        plain_result=lambda text: text,
                        get_sender_id=lambda: "ABCDEF0123456789ABCDEF0123456789",
                        get_platform_name=lambda: "qq_official",
                        get_platform_id=lambda: "official-bot",
                        unified_msg_origin="official-bot:GroupMessage:group-openid",
                        should_call_llm=Mock(),
                    )
                    with patch.object(plugin.app.rat, "query", wraps=plugin.app.rat.query) as query:
                        reply = [x async for x in plugin.rat(official_event)]
                        self.assertIn("OpenID", reply[0])
                        self.assertIn("#qqid", reply[0])
                        query.assert_not_awaited()
                    key = "official-bot:ABCDEF0123456789ABCDEF0123456789"
                    self.assertIn(key, [x async for x in plugin.qq_id(official_event)][0])
                    plugin._qq_bindings = [key + "=1718018032"]
                    for handler, feature in (
                        (plugin.rat, plugin.app.rat),
                        (plugin.info, plugin.app.info),
                        (plugin.lp, plugin.app.lp),
                        (plugin.navigation, plugin.app.navigation),
                        (plugin.where, plugin.app.where),
                        (plugin.fleet, plugin.app.fleet),
                        (plugin.ship_training, plugin.app.ship_training),
                    ):
                        with patch.object(
                            feature, "query", new=AsyncMock(return_value="ok")
                        ) as query:
                            self.assertEqual([x async for x in handler(official_event)], ["ok"])
                            self.assertEqual(query.await_args.args[-1], "1718018032")
                    plugin._qq_bindings = [key + "=1718018032", key + "=12345678"]
                    with patch.object(plugin.app.rat, "query", new=AsyncMock()) as query:
                        self.assertIn("OpenID", [x async for x in plugin.rat(official_event)][0])
                        query.assert_not_awaited()
                    plugin._qq_bindings = [key + "=1718018032"]
                    official_event.get_platform_id = lambda: "another-bot"
                    with patch.object(plugin.app.rat, "query", new=AsyncMock()) as query:
                        self.assertIn("OpenID", [x async for x in plugin.rat(official_event)][0])
                        query.assert_not_awaited()
                    official_event.get_platform_id = lambda: "official-bot"
                    official_event.get_sender_id = lambda: "12345678"
                    plugin._qq_bindings = []
                    with patch.object(plugin.app.rat, "query", new=AsyncMock()) as query:
                        self.assertIn("OpenID", [x async for x in plugin.rat(official_event)][0])
                        query.assert_not_awaited()
                    official_event.get_sender_id = lambda: "ABCDEF0123456789ABCDEF0123456789"
                    official_event.message_str = "#bind 1718018032"
                    self.assertIn(
                        "已绑定 QQ", [x async for x in plugin.hash_command(official_event)][0]
                    )
                    official_event.message_str = "#rat"
                    with patch.object(
                        plugin.app.rat, "query", new=AsyncMock(return_value="ok")
                    ) as query:
                        self.assertEqual(
                            [x async for x in plugin.hash_command(official_event)], ["ok"]
                        )
                        query.assert_awaited_once_with("1718018032")
                    # Exercise real feature parsing through both command entry paths.
                    with patch(
                        f"{package_name}.plugin.features.oil.service.fetch_oil_data",
                        return_value={"name": "河南", "p92": "8.62", "date": "2026-11-03"},
                    ) as fetch:
                        hash_event.message_str = "#油价 河南 92 8 500"
                        hashed = [x async for x in plugin.hash_command(hash_event)]
                        hash_event.message_str = "/油价 河南 92 8 500"
                        slashed = [x async for x in plugin.oil_price(hash_event)]
                        self.assertEqual(hashed, slashed)
                        self.assertIn("总成本：344.80元", hashed[0])
                        self.assertEqual(fetch.call_count, 2)
                        fetch.assert_called_with("河南")
                    with patch.object(
                        plugin.app.navigation.client,
                        "set_security_agents",
                        return_value={"message": "已提交"},
                    ) as agents:
                        hash_event.message_str = "#navrs Yuxan Axiom"
                        self.assertEqual(
                            [x async for x in plugin.hash_command(hash_event)], ["已提交"]
                        )
                        agents.assert_called_once_with("12345678", "Yuxan Axiom")
                    with patch.object(plugin.app.lp.client, "query", return_value="角色收益") as lp:
                        hash_event.message_str = "#lp Yuxan Nova"
                        self.assertEqual(
                            [x async for x in plugin.hash_command(hash_event)], ["角色收益"]
                        )
                        lp.assert_called_once_with("12345678", "Yuxan Nova")
                    # Every published alias must point to an existing async handler.
                    for handler_name in plugin._HASH_COMMANDS.values():
                        self.assertTrue(callable(getattr(plugin, handler_name)))
                    with patch.object(plugin.app.dkp, "handle", new=AsyncMock(return_value="DKP 报告")) as dkp:
                        for command in ["#dkp", "#DKP", "/DkP"]:
                            hash_event.message_str = command
                            handler = plugin.hash_command if command.startswith("#") else plugin.dkp
                            self.assertEqual([x async for x in handler(hash_event)], ["DKP 报告"])
                            self.assertEqual(dkp.await_args.args[-1], "12345678")
                        self.assertEqual(dkp.await_count, 3)
                    with patch.object(plugin.app.dkp, "ranking", new=AsyncMock(return_value="月榜")) as ranking:
                        for command in ["#dkprank", "#DKPRANK 2", "/DkpRank"]:
                            hash_event.message_str = command
                            handler = plugin.hash_command if command.startswith("#") else plugin.dkp_rank
                            self.assertEqual([x async for x in handler(hash_event)], ["月榜"])
                            ranking.assert_awaited_with(command.replace("#", "/", 1))
                    self.assertNotIn("pap", plugin._HASH_COMMANDS)
                    self.assertNotIn("paprank", plugin._HASH_COMMANDS)
                    qa_event = SimpleNamespace(
                        message_str="/add .xx 解答  答\n第二行",
                        plain_result=lambda text: text,
                        should_call_llm=Mock(),
                        stop_event=Mock(),
                    )
                    self.assertEqual(
                        [x async for x in plugin.qa_add(qa_event)], ["已添加问答：.xx"]
                    )
                    qa_event.message_str = ".xx"
                    qa_event.stop_event.reset_mock()
                    self.assertEqual(
                        [x async for x in plugin.qa_answer(qa_event)], ["解答  答\n第二行"]
                    )
                    qa_event.stop_event.assert_called_once_with()
                    with patch.object(
                        plugin.qa_replies, "reply", new=AsyncMock(return_value=None)
                    ) as rich_reply:
                        self.assertEqual([x async for x in plugin.qa_answer(qa_event)], [])
                        rich_reply.assert_awaited_once_with(qa_event, ".xx", "解答  答\n第二行")
                    qa_event.stop_event.reset_mock()
                    qa_event.message_str = ".不存在"
                    self.assertEqual([x async for x in plugin.qa_answer(qa_event)], [])
                    qa_event.stop_event.assert_not_called()
                    fitting_event = SimpleNamespace(
                        message_str="/fitt",
                        plain_result=lambda text: text,
                        get_sender_id=lambda: "1718018032",
                        get_platform_name=lambda: "aiocqhttp",
                        get_message_type=lambda: SimpleNamespace(name="GROUP_MESSAGE"),
                        unified_msg_origin="qq:GroupMessage:123",
                        should_call_llm=Mock(),
                        stop_event=Mock(),
                    )
                    replies = [item async for item in plugin.fitting(fitting_event)]
                    self.assertIn("仅限私聊", replies[0])
                    self.assertFalse(plugin.app.fitting.sessions)
                    fitting_event.get_message_type = lambda: SimpleNamespace(name="FRIEND_MESSAGE")
                    fitting_event.unified_msg_origin = "qq:FriendMessage:1718018032"
                    self.assertIn(
                        "请输入角色名", [x async for x in plugin.fitting(fitting_event)][0]
                    )
                    fitting_event.message_str = "角色名"
                    self.assertIn(
                        "请发送配置", [x async for x in plugin.fitting_input(fitting_event)][0]
                    )
                    plugin.app.fitting.client.import_fitting = Mock()
                    fitting_event.message_str = "[Rifter, Travel]\nDamage Control II"
                    self.assertIn(
                        "导入成功", [x async for x in plugin.fitting_input(fitting_event)][0]
                    )
                    plugin.app.fitting.client.import_fitting.assert_called_once_with(
                        "1718018032", "角色名", "[Rifter, Travel]\nDamage Control II"
                    )
                    event = SimpleNamespace(
                        message_str="/help",
                        plain_result=lambda text: text,
                        should_call_llm=lambda value: setattr(event, "call_llm", value),
                        stop_event=Mock(),
                    )
                    self.assertEqual(
                        [item async for item in plugin.help(event)],
                        [plugin.app.help.TEXT],
                    )
                    self.assertTrue(event.call_llm)
                    event.stop_event.assert_called_once_with()
                    plugin.app.eve_dt.query = AsyncMock(return_value="EVE服务器状态：已开服")
                    event = SimpleNamespace(message_str="/status", plain_result=lambda text: text)
                    self.assertEqual(
                        [item async for item in plugin.status(event)],
                        ["EVE服务器状态：已开服"],
                    )
                    plugin.app.eve_dt.query.assert_awaited_once_with()
                    for method, feature in (
                        (plugin.dnf_gold_ratio, plugin.app.gold),
                        (plugin.oil_price, plugin.app.oil),
                        (plugin.egg_price, plugin.app.egg),
                    ):
                        feature.query = AsyncMock(return_value="查询结果")
                        event = SimpleNamespace(
                            message_str="油价 河南", plain_result=lambda text: text
                        )
                        self.assertEqual([item async for item in method(event)], ["查询结果"])
                    plugin.app.gold.query.side_effect = RuntimeError("private details")
                    with self.assertLogs("test.astrbot", level="ERROR"):
                        result = [item async for item in plugin.dnf_gold_ratio(event)]
                    self.assertEqual(result, ["金币比例查询出现异常，请稍后重试"])
                    plugin.app.rat.query = AsyncMock(return_value="RAT 查询结果")
                    event.sender = SimpleNamespace(user_id="123456")
                    self.assertEqual([item async for item in plugin.rat(event)], ["RAT 查询结果"])
                    plugin.app.rat.query.assert_awaited_once_with("123456")
                    plugin.app.rat.query.side_effect = RuntimeError("upstream unavailable")
                    with self.assertLogs("test.astrbot", level="ERROR"):
                        result = [item async for item in plugin.rat(event)]
                    self.assertEqual(
                        result, ["没有找到角色。请先注册eve.oofo.cc 绑定角色和绑定QQ后使用。"]
                    )
                    plugin.app.info.query = AsyncMock(return_value="用户信息")
                    self.assertEqual([item async for item in plugin.info(event)], ["用户信息"])
                    plugin.app.info.query.assert_awaited_once_with("123456")
                    plugin.app.info.query.side_effect = RuntimeError("upstream unavailable")
                    with self.assertLogs("test.astrbot", level="ERROR"):
                        result = [item async for item in plugin.info(event)]
                    self.assertEqual(
                        result, ["没有找到角色。请先注册eve.oofo.cc 绑定角色和绑定QQ后使用。"]
                    )
                    plugin.app.timer.query = AsyncMock(return_value="时间结果")
                    event.message_str = "/timer 2.2.5"
                    self.assertEqual([item async for item in plugin.timer(event)], ["时间结果"])
                    plugin.app.timer.query.assert_awaited_once_with("/timer 2.2.5")
                    plugin.app.ship.query = AsyncMock(
                        return_value=SimpleNamespace(
                            text="乌鸦级舰船资料", html="<html>ship</html>"
                        )
                    )
                    plugin.html_render = AsyncMock(return_value="/tmp/ship.png")
                    event.message_str = "/ship 乌鸦级"
                    event.chain_result = lambda chain: chain
                    self.assertEqual(
                        [item async for item in plugin.ship(event)],
                        [[("image-file", "/tmp/ship.png")]],
                    )
                    plugin.app.ship.query.assert_awaited_once_with("/ship 乌鸦级")
                    plugin.app.ship_training.query = AsyncMock(return_value="乌鸦级舰船训练")
                    event.message_str = "/train 乌鸦级"
                    self.assertEqual(
                        [item async for item in plugin.ship_training(event)],
                        ["乌鸦级舰船训练"],
                    )
                    plugin.app.ship_training.query.assert_awaited_once_with(
                        "/train 乌鸦级", "123456"
                    )
                    plugin.app.kb.query = AsyncMock(return_value="KB 查询结果")
                    event.message_str = "/kb Yuxan Axiom"
                    self.assertEqual([item async for item in plugin.kb(event)], ["KB 查询结果"])
                    plugin.app.kb.query.assert_awaited_once_with("/kb Yuxan Axiom")
                    plugin.app.kb.query_recent = AsyncMock(
                        return_value=SimpleNamespace(text="KB 最近击杀", html="<html>kb</html>")
                    )
                    event.message_str = "/kbk 2124698588"
                    event.chain_result = lambda chain: chain
                    plugin.html_render = AsyncMock(return_value="/tmp/kb.png")
                    self.assertEqual(
                        [item async for item in plugin.kb_kills(event)],
                        [
                            "正在查询击毁数据，请稍候……",
                            [("image-file", "/tmp/kb.png")],
                        ],
                    )
                    plugin.app.kb.query_recent.assert_awaited_once_with("/kbk 2124698588", "kills")
                    event.message_str = "/kbl 2124698588"
                    plugin.app.kb.query_recent = AsyncMock(
                        return_value=SimpleNamespace(text="KB 最近损失", html="")
                    )
                    self.assertEqual(
                        [item async for item in plugin.kb_losses(event)],
                        ["正在查询损失数据，请稍候……", "KB 最近损失"],
                    )
                    plugin.app.kb.query_recent.assert_awaited_once_with("/kbl 2124698588", "losses")
                    plugin.app.kb_watch.subscribe = AsyncMock(return_value="订阅成功")
                    event.message_str = "/subkb"
                    event.get_platform_name = lambda: "aiocqhttp"
                    event.unified_msg_origin = "onebot:GroupMessage:123456"
                    event.get_group_id = lambda: "123456"
                    self.assertEqual([item async for item in plugin.subkb(event)], ["订阅成功"])
                    self.assertEqual(plugin.app.kb_watch.subscribe.await_args.args[0].session.umo, "onebot:GroupMessage:123456")
                    plugin.app.kb_watch.subscribe = AsyncMock(return_value="联盟订阅成功")
                    event.message_str = "/suballkb"
                    event.get_platform_name = lambda: "kook"
                    event.unified_msg_origin = "kook:GroupMessage:channel-1"
                    self.assertEqual(
                        [item async for item in plugin.suballkb(event)], ["联盟订阅成功"]
                    )
                    self.assertEqual(plugin.app.kb_watch.subscribe.await_args.kwargs, {"alliance": True})
                    self.assertEqual(plugin.app.kb_watch.subscribe.await_args.args[0].session.umo, "kook:GroupMessage:channel-1")
                    plugin.app.eve.handle = AsyncMock(return_value="EVE 查询结果")
                    event.message_str = "/jt PLEX * 500"
                    event.role = "admin"
                    event.sender = SimpleNamespace(user_id="42")
                    event.image_result = lambda path: f"IMAGE:{path}"
                    self.assertEqual(
                        [item async for item in plugin.eve_market(event)], ["EVE 查询结果"]
                    )
                    self.assertTrue(event.call_llm)
                    plugin.app.eve.handle.assert_awaited_once_with(
                        "/jt PLEX * 500", is_admin=True, actor="42"
                    )
                    plugin.app.eve.handle_collection = AsyncMock(return_value="EVE 合计结果")
                    event.message_str = "/col PLEX 500"
                    self.assertEqual(
                        [item async for item in plugin.eve_collection(event)],
                        ["EVE 合计结果"],
                    )
                    plugin.app.eve.handle_collection.assert_awaited_once_with("/col PLEX 500")
                    agent_event = SimpleNamespace(
                        message_str="/新人怎么加入军团",
                        plain_result=lambda text: text,
                        unified_msg_origin="qq:GroupMessage:group",
                        sender=SimpleNamespace(user_id="user"),
                        stop_event=Mock(),
                    )
                    plugin.app.weknora.ask = AsyncMock(return_value="Agent 回答")
                    self.assertEqual([x async for x in plugin.weknora_fallback(agent_event)], [])
                    plugin.app.weknora.enabled = True
                    with patch.object(module.agent, "should_forward", return_value=True):
                        self.assertEqual(
                            [x async for x in plugin.weknora_fallback(agent_event)],
                            ["Agent 回答"],
                        )
                    plugin.app.weknora.ask.assert_awaited_once_with(
                        "[发言人：群成员；用户标识：user]\n新人怎么加入军团", module.agent.conversation_key(agent_event),
                        "Group-group",
                    )
                    agent_event.stop_event.assert_called_once_with()
                    self.assertTrue(agent_event.call_llm)
                    plugin.app.weknora.ask.return_value = '说明\n![示意图](https://example.com/image.png)'
                    with patch.object(module.agent, "should_forward", return_value=True), patch.object(
                        plugin.qa_replies, "reply", new=AsyncMock(return_value=None),
                    ) as send:
                        self.assertEqual([x async for x in plugin.weknora_fallback(agent_event)], [])
                        send.assert_awaited_once_with(
                            agent_event, "/agent", '说明\n![示意图](https://example.com/image.png)',
                        )
                    plugin.app.weknora.ask.reset_mock()
                    plugin.app.weknora.ask.return_value = 'Agent 回答'
                    with patch.object(module.agent, "should_forward", return_value=False):
                        self.assertEqual([x async for x in plugin.weknora_fallback(agent_event)], [])
                    plugin.app.weknora.ask.assert_not_awaited()
                    plugin.app.weknora.reset = AsyncMock(return_value="新会话")
                    result = [x async for x in plugin.weknora_reset(agent_event)]
                    self.assertIn("只有群主", result[0])
                    plugin.app.weknora.reset.assert_not_awaited()
                    agent_event.role = "admin"
                    self.assertEqual(
                        [x async for x in plugin.weknora_reset(agent_event)], ["新会话"],
                    )
                    plugin.app.weknora.reset.assert_awaited_once_with(module.agent.conversation_key(agent_event))
                    old = plugin.app
                    with patch.object(module, "PluginApplication", side_effect=ValueError("bad")):
                        with self.assertRaises(ValueError):
                            await plugin._apply_configuration(plugin.configuration.current)
                    self.assertIs(plugin.app, old)
                    await plugin._apply_configuration(plugin.configuration.current)
                    self.assertIsNot(plugin.app, old)
                    self.assertIs(plugin.app.fitting, old.fitting)
                    self.assertIs(plugin.app.weknora, old.weknora)
                    await plugin.terminate()
                    await plugin.terminate()
            finally:
                for name in list(sys.modules):
                    if name.startswith(package_name + "."):
                        sys.modules.pop(name, None)
