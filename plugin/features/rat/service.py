import asyncio
import logging
import re
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from ...core.identity import NotificationTarget
from ...core.subscriptions import SubscriptionRepository
from .client import EVE_BINDING_HINT, RatClient

logger = logging.getLogger(__name__)
SHANGHAI = ZoneInfo("Asia/Shanghai")


class RatFeature:
    def __init__(self, client: RatClient) -> None:
        self.client = client

    async def query(self, qq: str) -> str:
        qq = qq.strip()
        if not re.fullmatch(r"[1-9]\d{4,11}", qq):
            return "无法获取有效的用户 QQ"
        result = await asyncio.to_thread(self.client.query, qq)
        return result or "接口未返回内容"


class RatSubscriptionFeature:
    name = "rat_subscription"
    state_file = "rat_subscriptions.json"

    def __init__(self, config, store, notifier, rat: RatFeature, *, subscriptions=None) -> None:
        self.config = config
        self.store = store
        self.notifier = notifier
        self.rat = rat
        self.subscriptions = subscriptions or SubscriptionRepository(store)
        self.subscriptions.migrate_legacy(config)

    @property
    def enabled(self) -> bool:
        return bool(self.config.get("rat.subscription_enabled", True))

    async def toggle(self, qq):
        if not re.fullmatch(r"[1-9]\d{4,11}", qq.strip()):
            return "无法获取有效的用户 QQ"
        enabled = self.subscriptions.toggle(
            "rat",
            NotificationTarget("aiocqhttp", "", "FriendMessage", qq.strip()),
            qq=qq.strip(),
        )
        return (
            "RAT 订阅成功，每天北京时间 23:50 推送至 QQ 私聊。"
            if enabled
            else "已取消 RAT 每日私聊订阅。"
        )

    async def run(self) -> None:
        while True:
            try:
                now = datetime.now(SHANGHAI)
                target = datetime.combine(now.date(), time(23, 50), SHANGHAI)
                if now >= target:
                    target += timedelta(days=1)
                await asyncio.sleep((target - now).total_seconds())
                await self.send_daily(target.date().isoformat())
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("RAT 每日订阅任务异常")
                await asyncio.sleep(60)

    async def subscribe(self, identity):
        if not identity.qq or not re.fullmatch(r"[1-9]\d{4,11}", identity.qq):
            return "请先使用 /bind QQ号 绑定身份。"
        try:
            target = identity.private_target()
        except ValueError as exc:
            return str(exc)
        enabled = self.subscriptions.toggle(
            "rat",
            target,
            qq=identity.qq,
            owner=identity.binding_key,
        )
        return (
            "RAT 订阅成功，每天北京时间 23:50 推送到此机器人的私聊。"
            if enabled
            else "已取消 RAT 每日私聊订阅。"
        )

    async def send_daily(self, date: str) -> None:
        for key, record in self.subscriptions.records("rat"):
            if date in record["receipts"]:
                continue
            try:
                report = await self.rat.query(record["qq"])
                if not report or report in {EVE_BINDING_HINT, "接口未返回内容"}:
                    continue
                if not self.subscriptions.active(key):
                    continue
                if await self.notifier.send(NotificationTarget.from_dict(record["target"]), report):
                    self.subscriptions.mark_sent(key, date)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("RAT 订阅发送失败")
