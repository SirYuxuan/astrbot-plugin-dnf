"""验证 QQ 发送目标、按钮负载、模板和安全回退，避免重复广告。"""

import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock

from plugin.adapters.astrbot.qa_reply import QaReplySender
from plugin.core.config import PluginConfig


class QaReplyTests(unittest.IsolatedAsyncioTestCase):
    def event(self, *, group=True, platform="qq_official"):
        source = SimpleNamespace(
            group_openid="group-openid" if group else None,
            author=SimpleNamespace(user_openid="user-openid"),
        )
        return SimpleNamespace(
            get_platform_name=lambda: platform,
            message_obj=SimpleNamespace(raw_message=source, message_id="incoming-id"),
            bot=SimpleNamespace(
                api=SimpleNamespace(
                    post_group_message=AsyncMock(return_value={"id": "sent-id"}),
                    post_c2c_message=AsyncMock(return_value={"id": "sent-id"}),
                )
            ),
            plain_result=lambda text: text,
        )

    async def test_group_button_success_has_no_duplicate_reply(self):
        event = self.event()
        sender = QaReplySender(PluginConfig())
        self.assertIsNone(await sender.reply(event, " .ad ", "广告正文"))
        event.bot.api.post_group_message.assert_awaited_once()
        payload = event.bot.api.post_group_message.await_args.kwargs
        self.assertEqual(payload["group_openid"], "group-openid")
        self.assertEqual(payload["msg_id"], "incoming-id")
        self.assertEqual(payload["markdown"], {"content": "广告正文"})
        button = payload["keyboard"]["content"]["rows"][0]["buttons"][0]
        self.assertEqual(button["render_data"]["label"], "制造下单")
        self.assertEqual(
            button["action"],
            {
                "type": 0,
                "permission": {"type": 2},
                "data": "https://eden.oofo.cc/m",
            },
        )
        event.bot.api.post_c2c_message.assert_not_awaited()

    async def test_all_saved_answers_support_markdown_without_buttons(self):
        event = self.event()
        answer = "**加粗标题**\n\n[制造下单](https://eden.oofo.cc/m)"
        sender = QaReplySender(PluginConfig())
        self.assertIsNone(await sender.reply(event, ".other", answer))
        payload = event.bot.api.post_group_message.await_args.kwargs
        self.assertEqual(payload["markdown"], {"content": answer})
        self.assertNotIn("keyboard", payload)

    async def test_c2c_template_uses_openid_and_configured_parameter(self):
        event = self.event(group=False)
        sender = QaReplySender(
            PluginConfig(
                {
                    "qa_reply": {
                        "markdown_template_id": "approved-template",
                        "markdown_text_param": "body",
                    }
                }
            )
        )
        await sender.reply(event, ".ad", "两行\n正文")
        payload = event.bot.api.post_c2c_message.await_args.kwargs
        self.assertEqual(payload["openid"], "user-openid")
        self.assertEqual(
            payload["markdown"],
            {
                "custom_template_id": "approved-template",
                "params": [{"key": "body", "values": ["两行\n正文"]}],
            },
        )
        event.bot.api.post_group_message.assert_not_awaited()

    async def test_plain_platform_disabled_and_unsupported_source(self):
        for event, config in (
            (self.event(platform="aiocqhttp"), {}),
            (self.event(), {"qa_reply": {"enabled": False}}),
            (
                SimpleNamespace(
                    plain_result=lambda text: text, get_platform_name=lambda: "qq_official"
                ),
                {},
            ),
        ):
            sender = QaReplySender(PluginConfig(config))
            self.assertEqual(
                await sender.reply(event, ".ad", "广告"), "广告\n制造下单：https://eden.oofo.cc/m"
            )
        event = self.event(platform="aiocqhttp")
        sender = QaReplySender(PluginConfig())
        text = "制造下单：https://eden.oofo.cc/m"
        self.assertEqual(await sender.reply(event, ".ad", text), text)
        self.assertEqual(await sender.reply(event, ".other", "答案"), "答案")
        event.bot.api.post_group_message.assert_not_awaited()

    async def test_rejection_falls_back_but_unknown_delivery_does_not_resend(self):
        ForbiddenError = type("ForbiddenError", (Exception,), {})
        ServerError = type("ServerError", (Exception,), {})
        for error in (ForbiddenError(), TypeError(), ServerError("不允许发送原生 markdown")):
            event = self.event()
            event.bot.api.post_group_message.side_effect = error
            self.assertIn(
                "https://eden.oofo.cc/m",
                await QaReplySender(PluginConfig()).reply(event, ".ad", "正文"),
            )
        for result in (None, {}, {"code": 304003, "message": "denied"}):
            event = self.event()
            event.bot.api.post_group_message.return_value = result
            answer = await QaReplySender(PluginConfig()).reply(event, ".ad", "正文")
            self.assertEqual(answer is None, not bool(result))
        for error in (TimeoutError(), OSError(), ServerError("upstream failure")):
            event = self.event()
            event.bot.api.post_group_message.side_effect = error
            self.assertIsNone(await QaReplySender(PluginConfig()).reply(event, ".ad", "正文"))
            self.assertEqual(event.bot.api.post_group_message.await_count, 1)

    async def test_button_validation_normalization_and_limit(self):
        sender = QaReplySender(
            PluginConfig(
                {
                    "qa_reply": {
                        "links": [
                            "bad",
                            ".ad|下单|javascript:alert(1)",
                            ".ad|下单|https://user:test-password@example.org",
                            ".ad|下单|https://[",
                            ".ad|下单|https://example.org/a\nb",
                            ".ad|过长按钮文字文字文字文字|https://example.org",
                            *[f".my  ad|按钮{i}|https://example.org/{i}" for i in range(7)],
                        ]
                    }
                }
            )
        )
        self.assertNotIn(".ad", sender.buttons)
        self.assertEqual(len(sender.buttons[".my ad"]), 5)
        event = self.event()
        await sender.reply(event, ".my\tad", "正文")
        rows = event.bot.api.post_group_message.await_args.kwargs["keyboard"]["content"]["rows"]
        self.assertEqual(len(rows), 5)
