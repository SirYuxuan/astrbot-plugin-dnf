"""One notification path for official QQ, OneBot, and KOOK sessions."""

from ...core.config import PluginConfig
from ...core.identity import NotificationTarget


class AstrBotNotificationSender:
    def __init__(self, context, config: PluginConfig):
        self._context = context
        self._config = config

    def _resolve(self, target):
        if target.bot_id:
            return target.umo
        # Legacy numeric addresses are OneBot-only. Ambiguous instances fail
        # closed rather than choosing the first bot and leaking a private report.
        if target.platform != "aiocqhttp":
            return None
        matches = [
            p
            for p in self._context.platform_manager.get_insts()
            if p.meta().name == target.platform
        ]
        if len(matches) != 1:
            return None
        return f"{matches[0].meta().id}:{target.message_type}:{target.recipient_id}"

    async def send(self, target, message="", *, image="", card=None):
        session = self._resolve(target)
        if not session:
            return False
        from astrbot.api import message_components as Comp
        from astrbot.api.event import MessageChain

        chain = MessageChain()
        if message:
            chain.message(message)
        if image:
            chain.chain.append(
                Comp.Image.fromURL(image)
                if image.startswith(("http://", "https://"))
                else Comp.Image.fromFileSystem(image)
            )
        if card is not None:
            chain.chain.append(Comp.Json(card))
        if not message and not image and card is None:
            return False
        return bool(await self._context.send_message(session, chain))

    def legacy_target(self, recipient, message_type):
        platform = str(self._config.get("platform.name", "aiocqhttp"))
        # A numeric QQ or group number can never be an official QQ OpenID.
        return NotificationTarget(platform, "", message_type, str(recipient))

    # Preserve older extension points while routing everything through send().
    async def send_group(self, group_id, message):
        return await self.send(self.legacy_target(group_id, "GroupMessage"), message)

    async def send_private(self, user_id, message):
        return await self.send(self.legacy_target(user_id, "FriendMessage"), message)

    async def send_private_image(self, user_id, path):
        return await self.send(self.legacy_target(user_id, "FriendMessage"), image=path)

    async def send_session(self, session, message):
        if not session.strip():
            return False
        return await self.send(NotificationTarget.from_umo(session), message)

    async def send_session_card(self, session, card):
        if not session.strip():
            return False
        return await self.send(NotificationTarget.from_umo(session), card=card)


AstrBotGroupNotifier = AstrBotNotificationSender
