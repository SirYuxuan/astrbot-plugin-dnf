"""发送自定义问答 Markdown、可选链接按钮及普通文本回退。"""

import logging
import secrets
from urllib.parse import urlsplit

logger = logging.getLogger(__name__)


class QaReplySender:
    def __init__(self, config):
        self.enabled = config.get("qa_reply.enabled", True)
        self.template_id = str(config.get("qa_reply.markdown_template_id", "")).strip()
        self.text_param = str(config.get("qa_reply.markdown_text_param", "text")).strip()
        self.buttons = {}
        entries = config.get("qa_reply.links", [])
        for entry in entries if isinstance(entries, list) else []:
            parts = str(entry).split("|", 2)
            if len(parts) != 3:
                logger.warning("忽略问答按钮配置：格式应为 .关键词|按钮文字|https://地址")
                continue
            key, label, url = (part.strip() for part in parts)
            key = " ".join(key.split())
            try:
                parsed = urlsplit(url)
                valid = (
                    parsed.scheme in ("http", "https")
                    and parsed.hostname
                    and not parsed.username
                    and not parsed.password
                    and not any(char.isspace() or ord(char) < 32 for char in url)
                )
            except ValueError:
                valid = False
            if not key.startswith(".") or not label or not valid:
                logger.warning("忽略无效的问答按钮配置")
                continue
            if len(label) > 10 or len(url.encode("utf-8")) > 1024:
                logger.warning("忽略问答按钮配置：文字最多 10 字，地址最多 1024 字节")
                continue
            buttons = self.buttons.setdefault(key, [])
            if len(buttons) < 5:
                buttons.append((label, url))

    async def reply(self, event, question: str, answer: str):
        """返回普通消息结果；原生按钮已直接发送时返回 None，避免重复回复。"""
        buttons = self.buttons.get(" ".join(question.split()), [])
        fallback = answer
        for label, url in buttons:
            if url not in fallback:
                fallback += f"\n{label}：{url}"
        if not self.enabled:
            return event.plain_result(fallback)
        getter = getattr(event, "get_platform_name", None)
        platform = str(getter() if callable(getter) else getattr(event, "platform_name", ""))
        if not platform.strip().startswith(("qq_official", "qqofficial")):
            return event.plain_result(fallback)

        source = getattr(getattr(event, "message_obj", None), "raw_message", None)
        api = getattr(getattr(event, "bot", None), "api", None)
        group = getattr(source, "group_openid", None)
        user = getattr(getattr(source, "author", None), "user_openid", None)
        message_id = getattr(getattr(event, "message_obj", None), "message_id", None)
        if api is None or not message_id or (not group and not user):
            return event.plain_result(fallback)
        method = getattr(api, "post_group_message" if group else "post_c2c_message", None)
        if not callable(method):
            return event.plain_result(fallback)

        markdown = {"content": answer}
        if self.template_id:
            markdown = {
                "custom_template_id": self.template_id,
                "params": [{"key": self.text_param, "values": [answer]}],
            }
        keyboard = {
            "content": {
                "rows": [
                    {
                        "buttons": [
                            {
                                "id": f"qa_link_{index}",
                                "render_data": {"label": label, "visited_label": label, "style": 1},
                                "action": {"type": 0, "permission": {"type": 2}, "data": url},
                            }
                        ]
                    }
                    for index, (label, url) in enumerate(buttons)
                ]
            }
        }
        try:
            result = await method(
                **{
                    "group_openid" if group else "openid": group or user,
                    "msg_type": 2,
                    "msg_id": message_id,
                    "msg_seq": secrets.randbelow(10000) + 1,
                    "markdown": markdown,
                    **({"keyboard": keyboard} if buttons else {}),
                }
            )
        except Exception as exc:
            # SDK 参数不兼容、明确的权限/请求拒绝可安全回退。传输失败或服务端异常
            # 可能发生在消息已送达之后，不自动重发，避免重复广告。
            rejected = isinstance(exc, (TypeError, AttributeError)) or type(exc).__name__ in {
                "AuthenticationFailedError",
                "ForbiddenError",
                "NotFoundError",
                "MethodNotAllowedError",
                "SequenceNumberError",
            }
            if type(exc).__name__ == "ServerError":
                detail = str(exc).casefold()
                rejected = "markdown" in detail and any(
                    marker in detail for marker in ("不允许", "未开通", "not allow", "permission")
                )
            logger.warning(
                "QQ 问答 Markdown 发送%s（%s）", "被拒绝" if rejected else "结果未知", type(exc).__name__
            )
            if rejected:
                return event.plain_result(fallback)
            return None
        if isinstance(result, dict) and result.get("id"):
            return None
        if isinstance(result, dict) and result.get("code"):
            logger.warning("QQ 问答 Markdown 被拒绝（code=%s），回退文字链接", result["code"])
            return event.plain_result(fallback)
        logger.warning("QQ 问答 Markdown 发送未返回消息 ID，结果未知，不重复发送")
        return None
