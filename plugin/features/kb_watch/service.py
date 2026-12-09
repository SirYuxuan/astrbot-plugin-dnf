from __future__ import annotations

import asyncio
import logging
import re
from typing import Any

import requests

from ...core.feature import MonitorFeature
from ...core.identity import NotificationTarget
from ...core.subscriptions import SubscriptionRepository
from ..eve.catalog import EveCatalog
from ..kb.renderer import KbKillmailRenderer
from .client import ZkillLiveClient
from .formatter import KbWatchFormatter

logger = logging.getLogger(__name__)


class KbWatchFeature(MonitorFeature):
    name = "kb_watch"
    YUXAN_LOSS_RECIPIENT = 1718018032

    def __init__(
        self,
        config,
        store,
        notifier,
        client: ZkillLiveClient,
        catalog: EveCatalog,
        *,
        renderer: KbKillmailRenderer | None = None,
        subscriptions=None,
    ):
        super().__init__(config, store, notifier)
        self.subscriptions = subscriptions or SubscriptionRepository(store)
        self.subscriptions.migrate_legacy(config)
        self.client = client
        self.catalog = catalog
        self.renderer = renderer or KbKillmailRenderer(client, catalog)
        self.html_renderer = None
        raw = self.store.load("kb_watch_state.json", {})
        self.state: dict[str, Any] = raw if isinstance(raw, dict) else {}

    def set_html_renderer(self, renderer) -> None:
        self.html_renderer = renderer

    @property
    def corporation_id(self) -> int:
        return int(self.config.get("kb_watch.corporation_id", 0))

    @property
    def alliance_id(self) -> int:
        return int(self.config.get("kb_watch.alliance_id", 0))

    @property
    def subscribers(self) -> list[int]:
        return sorted(
            {
                int(record["qq"])
                for _, record in self.subscriptions.records("kb")
                if record.get("qq") and record["target"]["platform"] == "aiocqhttp"
            }
        )

    @property
    def alliance_sessions(self) -> list[str]:
        return sorted(
            {
                NotificationTarget.from_dict(record["target"]).umo
                for _, record in self.subscriptions.records("alliance_kb")
            }
        )

    async def toggle(self, qq: str, *, is_group: bool) -> str:
        """Compatibility wrapper for older integrations with numeric OneBot QQs."""
        if not is_group:
            return "请在群聊中使用 /subkb"
        if not re.fullmatch(r"[1-9]\d{4,11}", qq.strip()):
            return "无法获取有效的用户 QQ"
        target = NotificationTarget("aiocqhttp", "", "FriendMessage", qq.strip())
        enabled = self.subscriptions.toggle("kb", target, qq=qq.strip())
        return (
            "军团 KB 订阅成功，记录将推送至 QQ 私聊，请先添加机器人好友。"
            if enabled
            else "已取消军团 KB 私聊订阅。"
        )

    async def toggle_alliance(self, session, *, platform_name, is_group):
        """Compatibility wrapper; new commands accept all supported group platforms."""
        if platform_name.casefold() != "kook" or not is_group:
            return "请在 KOOK 频道中使用 /suballkb"
        if not session.strip():
            return "无法获取当前 KOOK 频道会话"
        enabled = self.subscriptions.toggle(
            "alliance_kb", NotificationTarget.from_umo(session, "kook")
        )
        return (
            "联盟 KB 订阅成功，击杀和损失将推送至当前 KOOK 频道。"
            if enabled
            else "已取消当前 KOOK 频道的联盟 KB 订阅。"
        )

    async def subscribe(self, identity, *, alliance=False):
        if alliance:
            target = identity.session
            if target.message_type != "GroupMessage":
                return "请在群聊或频道中订阅联盟 KB。"
        elif identity.platform == "aiocqhttp":
            if identity.session.message_type != "GroupMessage":
                return "请在群聊中使用 /subkb"
            target = identity.private_target()
        else:
            target = identity.session
        enabled = self.subscriptions.toggle(
            "alliance_kb" if alliance else "kb",
            target,
            qq=identity.qq,
            owner=identity.binding_key,
        )
        if not enabled:
            return "已取消当前目标的 KB 订阅。"
        destination = "当前群或频道" if target.message_type == "GroupMessage" else "机器人私聊"
        return f"KB 订阅成功，后续战报将推送到{destination}。"

    async def _drain_notifications(self):
        for item_id, item, record in self.subscriptions.pending():
            if record is None:
                self.subscriptions.acknowledge(item_id)
                continue
            try:
                target = NotificationTarget.from_dict(record["target"])
                package, event_type = item["payload"]["package"], item["payload"]["event"]
                sent = False
                if target.platform == "kook":
                    card = await asyncio.to_thread(
                        self._formatter().format_card, package, event_type
                    )
                    try:
                        sent = await self.notifier.send(target, card=card)
                    except Exception:
                        logger.warning("KB 卡片发送失败，尝试文字降级")
                if not sent and target.platform != "kook" and callable(self.html_renderer):
                    try:
                        markup = await asyncio.to_thread(self.renderer.render, package, event_type)
                        image = await self.html_renderer(
                            markup,
                            {},
                            return_url=False,
                            options=self.renderer.image_render_options(markup),
                        )
                        if image:
                            sent = await self.notifier.send(target, image=str(image))
                    except Exception:
                        logger.warning("KB 图片发送失败，尝试文字降级")
                if not sent:
                    text = await asyncio.to_thread(
                        self._formatter().format_text, package, event_type
                    )
                    sent = await self.notifier.send(target, text)
                if sent:
                    self.subscriptions.acknowledge(item_id)
                else:
                    self.subscriptions.defer(item_id)
            except asyncio.CancelledError:
                raise
            except Exception:
                self.subscriptions.defer(item_id)
                logger.exception("KB 通知发送失败，保留待发送记录")

    async def _queue_notifications(
        self, package, corporation_event, alliance_event, restricted_loss
    ):
        for topic, event in [("kb", corporation_event), ("alliance_kb", alliance_event)]:
            for key, record in self.subscriptions.records(topic):
                if restricted_loss:
                    # Restricted losses must never reach a public group/channel.
                    target = NotificationTarget.from_dict(record["target"])
                    if (
                        str(record.get("qq")) != str(self.YUXAN_LOSS_RECIPIENT)
                        or target.message_type != "FriendMessage"
                    ):
                        continue
                    event = corporation_event or alliance_event
                if event:
                    self.subscriptions.enqueue(
                        key, str(package["killmail_id"]), {"package": package, "event": event}
                    )
        await self._drain_notifications()

    async def run(self) -> None:
        while True:
            try:
                await self._drain_notifications()
                has_corporation_target = (
                    bool(self.subscriptions.records("kb")) and self.corporation_id > 0
                )
                has_alliance_target = (
                    bool(self.subscriptions.records("alliance_kb")) and self.alliance_id > 0
                )
                if not has_corporation_target and not has_alliance_target:
                    await asyncio.sleep(30)
                    continue
                if not self.state.get("next_sequence"):
                    latest = await asyncio.to_thread(self.client.latest_sequence)
                    self.state["next_sequence"] = latest + 1
                    self._save_state()
                    await asyncio.sleep(6)
                    continue
                sequence = int(self.state["next_sequence"])
                package = await asyncio.to_thread(self.client.package, sequence)
                if package is None:
                    await self._handle_missing_sequence(sequence)
                    continue
                await self._process_package(package)
                self.state["next_sequence"] = sequence + 1
                self._save_state()
                await asyncio.sleep(0.1)
            except asyncio.CancelledError:
                raise
            except (requests.RequestException, ValueError, TypeError):
                logger.exception("zKillboard 军团订阅数据读取失败")
                await asyncio.sleep(6)
            except Exception:
                logger.exception("zKillboard 军团订阅任务异常")
                await asyncio.sleep(6)

    async def _handle_missing_sequence(self, sequence: int) -> None:
        latest = await asyncio.to_thread(self.client.latest_sequence)
        if latest > sequence:
            self.state["next_sequence"] = latest + 1
            self._save_state()
        await asyncio.sleep(6)

    async def _process_package(self, package: dict[str, Any]) -> None:
        killmail_id = self._integer(package.get("killmail_id"))
        if killmail_id <= 0 or killmail_id in self._seen_ids():
            return
        corporation_event = self._event_type(package)
        alliance_event = self._alliance_event_type(package)
        restricted_loss = await asyncio.to_thread(
            self._is_restricted_loss, package, corporation_event, alliance_event
        )
        await self._queue_notifications(package, corporation_event, alliance_event, restricted_loss)
        self.state["seen_killmail_ids"] = (self._seen_ids() + [killmail_id])[-500:]
        self._save_state()

    def _is_restricted_loss(
        self,
        package: dict[str, Any],
        corporation_event: str | None,
        alliance_event: str | None,
    ) -> bool:
        event_types = (corporation_event, alliance_event)
        if not any(event and "损失" in event for event in event_types):
            return False
        esi = package.get("esi")
        victim = esi.get("victim") if isinstance(esi, dict) else None
        if not isinstance(victim, dict):
            return False
        character_id = self._integer(victim.get("character_id"))
        if character_id <= 0:
            return False
        name = self.client.names([character_id]).get(character_id)
        if not name:
            raise ValueError(f"无法解析 KB 损失角色名: character_id={character_id}")
        return str(name).strip().casefold().startswith("yuxan")

    def _event_type(self, package: dict[str, Any]) -> str | None:
        return self._event_type_for(
            package, entity_key="corporation_id", entity_id=self.corporation_id, label="军团"
        )

    def _alliance_event_type(self, package: dict[str, Any]) -> str | None:
        return self._event_type_for(
            package, entity_key="alliance_id", entity_id=self.alliance_id, label="联盟"
        )

    def _event_type_for(
        self, package: dict[str, Any], *, entity_key: str, entity_id: int, label: str
    ) -> str | None:
        if entity_id <= 0:
            return None
        esi = package.get("esi")
        if not isinstance(esi, dict):
            return None
        victim = esi.get("victim") if isinstance(esi.get("victim"), dict) else {}
        attackers = esi.get("attackers") if isinstance(esi.get("attackers"), list) else []
        is_loss = self._integer(victim.get(entity_key)) == entity_id
        is_kill = any(
            isinstance(attacker, dict) and self._integer(attacker.get(entity_key)) == entity_id
            for attacker in attackers
        )
        if is_loss and is_kill:
            return f"{label}内部损失"
        if is_loss:
            return f"{label} KB 损失"
        if is_kill:
            return f"{label} KB 击杀"
        return None

    def _formatter(self) -> KbWatchFormatter:
        return KbWatchFormatter(self.client, self.catalog)

    def _seen_ids(self) -> list[int]:
        value = self.state.get("seen_killmail_ids", [])
        if not isinstance(value, list):
            return []
        return [item for item in (self._integer(raw) for raw in value) if item > 0]

    def _save_state(self) -> None:
        self.store.save("kb_watch_state.json", self.state)

    @staticmethod
    def _valid_subscribers(values: Any) -> list[int]:
        if not isinstance(values, list):
            return []
        result = []
        for value in values:
            text = str(value).strip()
            if re.fullmatch(r"[1-9]\d{4,11}", text):
                result.append(int(text))
        return sorted(set(result))

    @staticmethod
    def _integer(value: Any) -> int:
        try:
            return int(value)
        except (TypeError, ValueError):
            return 0
