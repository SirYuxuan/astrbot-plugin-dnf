import json
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import AsyncMock, Mock, patch

from plugin.core.config import ConfigError, PluginConfig, validate_config
from plugin.core.identity import ActorIdentity, NotificationTarget
from plugin.core.storage import SQLiteStateStore
from plugin.core.subscriptions import SubscriptionRepository
from plugin.features.kb_watch.service import KbWatchFeature
from plugin.features.rat.service import RatFeature, RatSubscriptionFeature


class SQLiteTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)

    def test_migrates_json_once_and_preserves_originals_and_new_state(self):
        legacy = self.base / "legacy"
        legacy.mkdir()
        (legacy / "weknora_sessions.json").write_text('{"session":{"id":"history"}}')
        store = SQLiteStateStore(self.base / "current", legacy)
        self.assertEqual(store.load("weknora_sessions.json", {}), {"session": {"id": "history"}})
        store.save("weknora_sessions.json", {"new": True})
        self.assertEqual(
            SQLiteStateStore(store.base_dir, legacy).load("weknora_sessions.json", {}),
            {"new": True},
        )
        self.assertEqual(
            json.loads((legacy / "weknora_sessions.json").read_text()),
            {"session": {"id": "history"}},
        )
        self.assertEqual(store.database.stat().st_mode & 0o777, 0o600)

    def test_corrupt_json_fails_without_seeding_empty_database(self):
        (self.base / "broken.json").write_text("{broken")
        store = SQLiteStateStore(self.base)
        with self.assertRaises(ValueError):
            store.load("broken.json", {})
        (self.base / "broken.json").write_text('{"recovered":true}')
        self.assertEqual(store.load("broken.json", {}), {"recovered": True})

    def test_transaction_rollback_and_competing_writers(self):
        stores = [SQLiteStateStore(self.base), SQLiteStateStore(self.base)]
        stores[0].save("counter", {"n": 0})

        def increment(index):
            for _ in range(30):
                stores[index].update("counter", {}, lambda value: value.update(n=value["n"] + 1))

        with ThreadPoolExecutor(max_workers=2) as pool:
            list(pool.map(increment, [0, 1]))
        self.assertEqual(stores[0].load("counter", {}), {"n": 60})

        def fail(value):
            value["n"] = 999
            raise RuntimeError("rollback")

        with self.assertRaises(RuntimeError):
            stores[0].update("counter", {}, fail)
        self.assertEqual(stores[1].load("counter", {}), {"n": 60})

    def test_export_is_a_restorable_snapshot_without_overwriting_old_json(self):
        store = SQLiteStateStore(self.base / "live")
        store.save("qq_identity_bindings.json", {"bot:opaque": "1718018032"})
        store.save("subscriptions_v2.json", {"records": {}})
        destination = self.base / "snapshot"
        self.assertEqual(store.export_json(destination), 2)
        restored = SQLiteStateStore(destination)
        self.assertEqual(
            restored.load("qq_identity_bindings.json", {}), {"bot:opaque": "1718018032"}
        )
        with self.assertRaises(FileExistsError):
            store.export_json(destination)

    def test_legacy_subscriptions_and_receipts_import_exactly_once(self):
        (self.base / "rat_subscriptions.json").write_text(
            json.dumps(
                {
                    "subscribers": ["1718018032"],
                    "sent_dates": {"1718018032": "2026-12-09"},
                }
            )
        )
        (self.base / "kb_watch_state.json").write_text(
            json.dumps(
                {
                    "subscriber_qq_ids": [1718018032],
                    "alliance_session_origins": ["kook:GroupMessage:channel"],
                    "next_sequence": 12345,
                    "seen_killmail_ids": [5],
                }
            )
        )
        store = SQLiteStateStore(self.base)
        repo = SubscriptionRepository(store)
        repo.migrate_legacy(PluginConfig())
        self.assertEqual(repo.records("rat")[0][1]["receipts"], ["2026-12-09"])
        self.assertEqual(len(repo.records("kb")), 1)
        self.assertEqual(len(repo.records("alliance_kb")), 1)
        target = NotificationTarget("aiocqhttp", "", "FriendMessage", "1718018032")
        self.assertFalse(repo.toggle("rat", target))
        repo.migrate_legacy(PluginConfig())
        self.assertEqual(repo.records("rat"), [])
        self.assertEqual(store.load("kb_watch_state.json", {})["next_sequence"], 12345)
        explicit = NotificationTarget("aiocqhttp", "onebot-1", "FriendMessage", "1718018032")
        self.assertFalse(repo.toggle("kb", explicit))
        self.assertEqual(repo.records("kb"), [])


class TargetTests(unittest.TestCase):
    def test_opaque_ids_roundtrip_and_bot_isolation(self):
        a = NotificationTarget.from_umo("bot-a:GroupMessage:OPAQUE-GROUP", "qq_official")
        b = NotificationTarget.from_umo("bot-b:GroupMessage:OPAQUE-GROUP", "qq_official")
        self.assertEqual(NotificationTarget.from_dict(a.to_dict()), a)
        self.assertNotEqual(
            SubscriptionRepository.record_id("kb", a), SubscriptionRepository.record_id("kb", b)
        )
        identity = ActorIdentity("qq_official", "bot-a", "GROUP-MEMBER", a, "1718018032")
        with self.assertRaises(ValueError):
            identity.private_target()
        private = ActorIdentity(
            "qq_official",
            "bot-a",
            "C2C-OPENID",
            NotificationTarget.from_umo("bot-a:FriendMessage:C2C-OPENID", "qq_official"),
        )
        self.assertEqual(private.private_target().recipient_id, "C2C-OPENID")

    def test_config_model_rejects_unknown_fields_and_honors_new_umo_fields(self):
        config = {"gold": {"notify_umo": "bot:GroupMessage:G"}}
        validate_config(config)
        self.assertEqual(PluginConfig(config).get("gold.notify_umo"), "bot:GroupMessage:G")
        with self.assertRaises(ConfigError):
            validate_config({"gold": {"monitor_enabled": "false"}})


class DeliveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = SQLiteStateStore(self.tmp.name)
        self.repo = SubscriptionRepository(self.store)
        self.config = PluginConfig({"kb_watch": {"subscriber_qq_ids": []}})
        self.repo.migrate_legacy(self.config)
        self.sender = AsyncMock()
        self.sender.send.return_value = True

    async def asyncTearDown(self):
        self.tmp.cleanup()

    def identity(self, bot="qqbot", group=False):
        target = NotificationTarget(
            "qq_official",
            bot,
            "GroupMessage" if group else "FriendMessage",
            "GROUP" if group else "USER",
        )
        return ActorIdentity("qq_official", bot, "USER", target, "1718018032")

    async def test_rat_queries_business_qq_but_sends_to_c2c_openid_once(self):
        rat = RatFeature(Mock())
        rat.query = AsyncMock(return_value="私人收益")
        feature = RatSubscriptionFeature(
            self.config, self.store, self.sender, rat, subscriptions=self.repo
        )
        self.assertIn("私聊机器人", await feature.subscribe(self.identity(group=True)))
        self.assertEqual(self.repo.records("rat"), [])
        self.assertIn("订阅成功", await feature.subscribe(self.identity()))
        await feature.send_daily("2026-12-09")
        rat.query.assert_awaited_once_with("1718018032")
        self.sender.send.assert_awaited_once_with(self.identity().private_target(), "私人收益")
        feature = RatSubscriptionFeature(
            self.config,
            self.store,
            self.sender,
            rat,
            subscriptions=SubscriptionRepository(self.store),
        )
        await feature.send_daily("2026-12-09")
        self.sender.send.assert_awaited_once()

    async def test_failed_rat_delivery_does_not_commit_daily_receipt(self):
        rat = SimpleRat()
        feature = RatSubscriptionFeature(
            self.config, self.store, self.sender, rat, subscriptions=self.repo
        )
        await feature.subscribe(self.identity())
        self.sender.send.return_value = False
        await feature.send_daily("2026-12-09")
        self.assertEqual(self.repo.records("rat")[0][1]["receipts"], [])
        self.sender.send.return_value = True
        await feature.send_daily("2026-12-09")
        self.assertEqual(self.repo.records("rat")[0][1]["receipts"], ["2026-12-09"])

    def kb(self):
        client = Mock()
        client.names.return_value = {42: "Yuxan Axiom"}
        feature = KbWatchFeature(
            self.config, self.store, self.sender, client, Mock(), subscriptions=self.repo
        )
        formatter = Mock()
        formatter.format_text.return_value = "战报"
        feature._formatter = lambda: formatter
        return feature

    async def test_official_group_kb_persists_retries_and_receipts(self):
        feature = self.kb()
        self.assertIn("当前群", await feature.subscribe(self.identity(group=True)))
        package = {
            "killmail_id": 99,
            "esi": {"victim": {}, "attackers": [{"corporation_id": feature.corporation_id}]},
        }
        self.sender.send.return_value = False
        await feature._process_package(package)
        self.assertEqual(len(self.store.load(self.repo.KEY, {})["outbox"]), 1)
        self.assertEqual(self.repo.pending(), [])  # failure is backed off, not a hot loop
        future = time.time() + 4000
        self.sender.send.return_value = True
        with patch("plugin.core.subscriptions.time.time", return_value=future):
            await self.kb()._drain_notifications()
        self.sender.send.assert_awaited_with(self.identity(group=True).session, "战报")
        self.assertEqual(self.store.load(self.repo.KEY, {})["outbox"], {})
        count = self.sender.send.await_count
        await self.kb()._process_package(package)
        self.assertEqual(self.sender.send.await_count, count)

    async def test_restricted_loss_never_reaches_group_even_with_owner_qq(self):
        feature = self.kb()
        await feature.subscribe(self.identity(group=True))
        package = {
            "killmail_id": 100,
            "esi": {
                "victim": {"corporation_id": feature.corporation_id, "character_id": 42},
                "attackers": [],
            },
        }
        await feature._process_package(package)
        self.sender.send.assert_not_awaited()


class SimpleRat:
    query = AsyncMock(return_value="收益")
