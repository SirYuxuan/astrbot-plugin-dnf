import tempfile
import unittest
from unittest.mock import patch

from plugin.core.storage import JsonFileStore
from plugin.features.qq_identity.service import QqIdentityFeature


class QqIdentityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.store = JsonFileStore(self.directory.name)
        self.feature = QqIdentityFeature(self.store)

    async def test_binding_survives_reload_and_rebind_only_changes_current_actor(self):
        self.assertIn("已绑定", await self.feature.bind("/bind 1718018032", "bot:alice", "alice"))
        await self.feature.bind("#bind 12345678", "bot:bob", "bob")
        restored = QqIdentityFeature(self.store)
        self.assertEqual(restored.entries["bot:alice"], "1718018032")
        await restored.bind("/bind 87654321", "bot:alice", "alice")
        self.assertEqual(restored.entries, {"bot:alice": "87654321", "bot:bob": "12345678"})
        self.assertIn("无需重复", await restored.bind("/bind 87654321", "bot:alice", "alice"))
        self.assertEqual(QqIdentityFeature(self.store).entries, restored.entries)

    async def test_invalid_input_missing_actor_and_direct_qq_do_not_save(self):
        for message in (
            "/bind",
            "/bind abc",
            "/bind 012345",
            "/bind 1234",
            "/bind 1234567890123",
            "/bind 12345678 extra",
        ):
            await self.feature.bind(message, "bot:alice", "alice")
        await self.feature.bind("/bind 12345678", "bot:", "")
        self.assertIn(
            "不能",
            await self.feature.bind(
                "/bind 12345678", "onebot:87654321", "87654321", direct_qq="87654321"
            ),
        )
        self.assertFalse(self.feature.entries)
        self.assertFalse(self.store.path(self.feature.FILENAME).exists())

    async def test_admin_mapping_takes_precedence(self):
        await self.feature.bind("/bind 12345678", "bot:alice", "alice")
        configured = ["bot:alice=1718018032"]
        self.assertEqual(self.feature.bindings(configured), configured)
        reply = await self.feature.bind("/bind 87654321", "bot:alice", "alice", configured)
        self.assertIn("管理员", reply)
        self.assertEqual(self.feature.entries["bot:alice"], "12345678")

    async def test_write_failure_does_not_change_memory(self):
        with patch.object(self.store, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                await self.feature.bind("/bind 12345678", "bot:alice", "alice")
        self.assertFalse(self.feature.entries)
