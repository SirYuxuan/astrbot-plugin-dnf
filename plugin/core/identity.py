"""Opaque platform identities and durable destinations; QQ is business data only."""

from dataclasses import asdict, dataclass


@dataclass(frozen=True)
class NotificationTarget:
    platform: str
    bot_id: str
    message_type: str
    recipient_id: str

    def __post_init__(self):
        if self.message_type not in {"GroupMessage", "FriendMessage"}:
            raise ValueError("不支持的会话类型")
        if not self.platform or not self.recipient_id or ":" in self.bot_id:
            raise ValueError("通知目标不完整")
        if any(ord(c) < 32 for c in self.bot_id + self.recipient_id):
            raise ValueError("通知目标包含控制字符")

    @property
    def umo(self):
        if not self.bot_id:
            raise ValueError("历史通知目标尚未解析机器人实例")
        return f"{self.bot_id}:{self.message_type}:{self.recipient_id}"

    @property
    def key(self):
        return (self.platform, self.bot_id, self.message_type, self.recipient_id)

    def to_dict(self):
        return asdict(self)

    @classmethod
    def from_dict(cls, value):
        if not isinstance(value, dict) or any(
            not isinstance(value.get(k), str)
            for k in ["platform", "bot_id", "message_type", "recipient_id"]
        ):
            raise ValueError("通知目标格式无效")
        return cls(**{k: value[k] for k in ["platform", "bot_id", "message_type", "recipient_id"]})

    @classmethod
    def from_umo(cls, umo, platform="astrbot"):
        parts = umo.strip().split(":", 2)
        if len(parts) != 3 or not parts[0]:
            raise ValueError("UMO 格式无效")
        return cls(platform, *parts)


@dataclass(frozen=True)
class ActorIdentity:
    platform: str
    bot_id: str
    user_id: str
    session: NotificationTarget
    qq: str | None = None

    @property
    def binding_key(self):
        return f"{self.bot_id}:{self.user_id}"

    def private_target(self):
        # QQ group member openids are not interchangeable with C2C user openids.
        if self.session.message_type == "GroupMessage" and self.platform != "aiocqhttp":
            raise ValueError("请私聊机器人订阅个人报告，群成员 OpenID 不能作为私聊地址。")
        return NotificationTarget(self.platform, self.bot_id, "FriendMessage", self.user_id)
