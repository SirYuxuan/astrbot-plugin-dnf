"""Route slash questions without stealing registered commands from any plugin."""

import hashlib
import json
import re


def conversation_key(event):
    sender = getattr(event, "sender", None)
    getter = getattr(event, "get_sender_id", None)
    actor = str(getattr(sender, "user_id", "") or (getter() if callable(getter) else "")).strip()
    origin = str(getattr(event, "unified_msg_origin", "")).strip()
    getter = getattr(event, "get_platform_id", None)
    instance = str(getter() or "") if callable(getter) else ""
    if not actor or not origin:
        return None
    identity = [instance, "shared-group-v1", group_id(event)] if group_id(event) else [instance, origin, actor]
    return hashlib.sha256(json.dumps(
        identity, ensure_ascii=False,
    ).encode()).hexdigest()


def conversation_title(event, qq=None):
    """Use bound QQ when available; official adapters may expose only OpenIDs."""
    sender = getattr(event, "sender", None)
    getter = getattr(event, "get_sender_id", None)
    actor = str(qq or getattr(sender, "user_id", "") or (
        getter() if callable(getter) else ""
    ) or "未知用户").strip()
    group = group_id(event)
    return f"Group-{group}" if group else f"QQ-{actor}"


def group_id(event):
    getter = getattr(event, "get_group_id", None)
    group = (getter() if callable(getter) else "") or getattr(
        getattr(event, "message_obj", None), "group_id", ""
    )
    if not group:
        parts = str(getattr(event, "unified_msg_origin", "")).split(":", 2)
        if len(parts) == 3 and parts[1] == "GroupMessage":
            group = parts[2]
    return str(group or "")


def can_reset(event):
    if not group_id(event):
        return True
    role = getattr(event, "role", "")
    if str(getattr(role, "value", role)).casefold() == "admin":
        return True
    sender = getattr(event, "sender", None) or getattr(
        getattr(event, "message_obj", None), "sender", None,
    )
    role = getattr(sender, "role", "")
    return str(getattr(role, "value", role)).casefold() in {"admin", "owner"}


def group_question(event, query, qq=None):
    if not group_id(event):
        return query
    sender = getattr(event, "sender", None)
    getter = getattr(event, "get_sender_id", None)
    actor = qq or getattr(sender, "user_id", "") or (getter() if callable(getter) else "")
    name = str(getattr(sender, "nickname", "") or "群成员").replace("\n", " ")[:100]
    return f"[发言人：{name}；用户标识：{actor}]\n{query}"


def slash_query(event):
    """AstrBot may already have removed the global wake prefix."""
    text = str(getattr(event, "message_str", "")).strip()
    getter = getattr(event, "get_extra", None)
    prefix = getter("_consumed_wake_prefix") if callable(getter) else None
    if prefix:
        text = str(prefix) + text
    elif not text.startswith("/"):
        original = str(getattr(getattr(event, "message_obj", None), "message_str", "")).strip()
        if original.startswith("/"):
            text = original
    if not text.startswith("/"):
        return None
    return text[1:].strip() or None


def is_unmatched(event, query, handlers, command_types, own_handler):
    if event.is_stopped() or getattr(event, "_has_send_oper", False):
        return False
    # Match names only, never re-run filters (which can change permissions/params).
    # Include disabled commands too, so restrictions do not become AI questions.
    normalized = re.sub(r"\s+", " ", query)
    for handler in handlers:
        for item in handler.event_filters:
            if isinstance(item, command_types):
                for name in item.get_complete_command_names():
                    name = name.lstrip("/")
                    if normalized == name or normalized.startswith(name + " "):
                        return False
    activated = event.get_extra("activated_handlers")
    if activated is None:
        return False  # Unknown framework version: fail closed.
    # A matched regex is also a command route. Ordinary message listeners may coexist.
    for handler in activated:
        if getattr(handler.handler, "__func__", handler.handler) is own_handler:
            continue
        if any(type(item).__name__ == "RegexFilter" for item in handler.event_filters):
            return False
    return True


def should_forward(event, query, own_handler):
    try:
        from astrbot.core.star.filter.command import CommandFilter
        from astrbot.core.star.filter.command_group import CommandGroupFilter
        from astrbot.core.star.star_handler import EventType, star_handlers_registry
    except ImportError:
        return False
    return is_unmatched(
        event, query,
        star_handlers_registry.get_handlers_by_event_type(
            EventType.AdapterMessageEvent, only_activated=False,
        ),
        (CommandFilter, CommandGroupFilter), own_handler,
    )
