"""Platform-neutral subscriptions and delivery receipts, stored transactionally."""

import hashlib
import json
import time

from .identity import NotificationTarget


class SubscriptionRepository:
    KEY = "subscriptions_v2.json"

    def __init__(self, store):
        self.store = store

    def _mutate(self, change):
        update = getattr(self.store, "update", None)
        if callable(update):
            return update(self.KEY, {"records": {}, "migrated": []}, change)
        # Compatibility for offline tests and third-party JSON storage adapters.
        value = self.store.load(self.KEY, {"records": {}, "migrated": []})
        result = change(value)
        self.store.save(self.KEY, value)
        return result

    @staticmethod
    def record_id(topic, target):
        return hashlib.sha256(json.dumps([topic, *target.key]).encode()).hexdigest()

    def toggle(self, topic, target, *, qq=None, owner=""):
        key = self.record_id(topic, target)

        def change(value):
            records = value["records"]
            remove_key = key
            if key not in records and target.platform == "aiocqhttp" and target.bot_id:
                legacy = NotificationTarget(target.platform, "", target.message_type, target.recipient_id)
                legacy_key = self.record_id(topic, legacy)
                if legacy_key in records:
                    remove_key = legacy_key
            if remove_key in records:
                del records[remove_key]
                value["outbox"] = {
                    item_id: item
                    for item_id, item in value.get("outbox", {}).items()
                    if item["subscription"] != remove_key
                }
                return False
            records[key] = {
                "topic": topic,
                "target": target.to_dict(),
                "qq": qq,
                "owner": owner,
                "receipts": [],
            }
            return True

        return self._mutate(change)

    def records(self, topic):
        value = self.store.load(self.KEY, {"records": {}})
        result = []
        for key, record in value.get("records", {}).items():
            if record.get("topic") == topic:
                NotificationTarget.from_dict(record["target"])  # Refuse malformed routing data.
                result.append((key, record))
        return result

    def active(self, key):
        return key in self.store.load(self.KEY, {"records": {}}).get("records", {})

    def mark_sent(self, key, receipt):
        def change(value):
            record = value["records"].get(key)
            if record and receipt not in record["receipts"]:
                record["receipts"] = (record["receipts"] + [receipt])[-500:]

        self._mutate(change)

    def enqueue(self, key, receipt, payload):
        def change(value):
            record = value["records"].get(key)
            if record and receipt not in record["receipts"]:
                if len(value.get("outbox", {})) >= 2000 and f"{key}:{receipt}" not in value["outbox"]:
                    raise ValueError("KB 待发队列已满，暂停读取新事件，等待已有通知送达")
                value.setdefault("outbox", {}).setdefault(
                    f"{key}:{receipt}",
                    {"subscription": key, "receipt": receipt, "payload": payload},
                )

        self._mutate(change)

    def pending(self):
        value = self.store.load(self.KEY, {"records": {}})
        return [
            (key, item, value["records"].get(item["subscription"]))
            for key, item in value.get("outbox", {}).items()
            if item.get("next_attempt", 0) <= time.time()
        ][:100]

    def defer(self, item_id):
        def change(value):
            item = value.get("outbox", {}).get(item_id)
            if item:
                item["attempts"] = item.get("attempts", 0) + 1
                item["next_attempt"] = time.time() + min(
                    3600, 60 * 2 ** min(item["attempts"] - 1, 6)
                )

        self._mutate(change)

    def acknowledge(self, item_id):
        def change(value):
            item = value.setdefault("outbox", {}).pop(item_id, None)
            if item:
                record = value["records"].get(item["subscription"])
                if record and item["receipt"] not in record["receipts"]:
                    record["receipts"] = (record["receipts"] + [item["receipt"]])[-500:]

        self._mutate(change)

    def migrate_legacy(self, config):
        # Import each old source exactly once. An empty v2 collection after users
        # unsubscribe must never be re-seeded from the untouched rollback files.
        rat = self.store.load("rat_subscriptions.json", {})
        kb = self.store.load("kb_watch_state.json", {})
        sources = {
            "rat": [
                (
                    NotificationTarget("aiocqhttp", "", "FriendMessage", str(qq)),
                    str(qq),
                    rat.get("sent_dates", {}).get(str(qq)),
                )
                for qq in rat.get("subscribers", [])
                if self._valid_qq(qq)
            ],
            "kb": [
                (NotificationTarget("aiocqhttp", "", "FriendMessage", str(qq)), str(qq), None)
                for qq in kb.get("subscriber_qq_ids", config.get("kb_watch.subscriber_qq_ids", []))
                if self._valid_qq(qq)
            ],
            "alliance_kb": [
                (NotificationTarget.from_umo(umo, "kook"), None, None)
                for umo in kb.get("alliance_session_origins", [])
            ],
        }

        def change(value):
            for topic, entries in sources.items():
                if topic in value["migrated"]:
                    continue
                for target, qq, receipt in entries:
                    key = self.record_id(topic, target)
                    value["records"].setdefault(
                        key,
                        {
                            "topic": topic,
                            "target": target.to_dict(),
                            "qq": qq,
                            "owner": "",
                            "receipts": [receipt] if receipt else [],
                        },
                    )
                value["migrated"].append(topic)

        self._mutate(change)

    @staticmethod
    def _valid_qq(value):
        text = str(value)
        return (
            text.isascii() and text.isdigit() and 5 <= len(text) <= 12 and not text.startswith("0")
        )
