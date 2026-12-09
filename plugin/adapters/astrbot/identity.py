"""Translate framework events once, without guessing numeric QQ or OpenID types."""

from ...core.identity import ActorIdentity, NotificationTarget
from .commands import actor_id, platform_name, unified_origin


def event_identity(event, qq=None):
    platform = platform_name(event)
    target = NotificationTarget.from_umo(unified_origin(event), platform)
    actor = actor_id(event).strip()
    if not actor:
        raise ValueError("无法识别发送者")
    return ActorIdentity(platform, target.bot_id, actor, target, qq)
