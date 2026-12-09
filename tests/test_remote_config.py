import asyncio
import json
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, Mock, patch

from plugin.core.config import PluginConfig
from plugin.core.remote_config import (
    ConfigError,
    ConfigurationManager,
    NacosClient,
    effective_config,
)
from plugin.core.storage import JsonFileStore


class ConfigTests(unittest.TestCase):
    def test_merge_preserves_secrets_and_rejects_unknown_invalid_or_bootstrap_fields(self):
        local = PluginConfig({'weknora': {'api_key': 'private'}, 'dkp': {'token': 'secret'}})
        config = effective_config(local.snapshot(), {'eve_dt': {'notify_umo': 'bot:GroupMessage:g'}})
        self.assertEqual(config.get('weknora.api_key'), 'private')
        self.assertEqual(config.get('dkp.token'), 'secret')
        self.assertEqual(config.get('eve_dt.notify_umo'), 'bot:GroupMessage:g')
        for bad in [[], {'nacos': {}}, {'weknora': {'api_key': 'x'}},
                    {'dkp': {'token': 'x'}}, {'eve_dt': {'unknown': 1}},
                    {'eve_dt': {'monitor_enabled': 'false'}},
                    {'eve_dt': {'poll_interval_seconds': -1}},
                    {'eve_dt': {'notify_umo': '123'}}, {'oil': {'check_hour': 25}}]:
            with self.subTest(bad=bad), self.assertRaises(ConfigError):
                effective_config(local.snapshot(), bad)


class ClientTests(unittest.TestCase):
    def client(self):
        return NacosClient(PluginConfig().get('nacos'))

    def response(self, status, body):
        r = Mock(status_code=status)
        r.__enter__ = Mock(return_value=r)
        r.__exit__ = Mock(return_value=False)
        r.iter_content.return_value = [json.dumps(body).encode()]
        return r

    def test_fetch_signed_in_and_expired_token_reauth(self):
        client = self.client()
        client.token, client.expires_at = 'old', time.monotonic() + 100
        login = Mock(status_code=200)
        login.json.return_value = {'accessToken': 'new', 'tokenTtl': 18000}
        with patch('plugin.core.remote_config.requests.get', side_effect=[
            self.response(403, {}),
            self.response(200, {'code': 0, 'data': {'content': '{"eve_dt":{"monitor_enabled":false}}'}}),
        ]) as get, patch('plugin.core.remote_config.requests.post', return_value=login) as post:
            self.assertEqual(client.fetch(), {'eve_dt': {'monitor_enabled': False}})
        self.assertEqual(get.call_args.kwargs['params'], {
            'namespaceId': 'astrbot', 'groupName': 'ASTRBOT', 'dataId': 'yuxuandnf.yml',
        })
        self.assertFalse(get.call_args.kwargs['allow_redirects'])
        post.assert_called_once()

    def test_invalid_response_does_not_expose_body(self):
        for body in [{'code': 20004, 'data': None}, {'code': 0, 'data': {'content': 'secret invalid'}},
                     {'code': 0, 'data': {'content': '!!python/object/apply:os.system [secret]'}}]:
            client = self.client()
            client.token, client.expires_at = 'token', time.monotonic() + 100
            with patch('plugin.core.remote_config.requests.get', return_value=self.response(200, body)):
                with self.assertRaises(ConfigError) as caught:
                    client.fetch()
                self.assertNotIn('secret', str(caught.exception))

    def test_reads_yaml_with_comments_and_unicode(self):
        client = self.client()
        client.token, client.expires_at = 'token', time.monotonic() + 100
        body = {'code': 0, 'data': {'content': '# 注释\noil:\n  monitor_areas: [河南, 北京]\n'}}
        with patch('plugin.core.remote_config.requests.get', return_value=self.response(200, body)):
            self.assertEqual(client.fetch(), {'oil': {'monitor_areas': ['河南', '北京']}})


class ReloadTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.store = JsonFileStore(self.directory.name)
        self.apply = AsyncMock()
        self.manager = ConfigurationManager(PluginConfig({'nacos': {
            'enabled': True, 'auto_reload': False,
        }}), self.store, self.apply)
        self.manager.client.fetch = Mock(return_value={'oil': {'monitor_areas': ['北京']}})

    async def asyncTearDown(self):
        await self.manager.stop()
        self.directory.cleanup()

    async def test_reloads_once_and_caches_last_valid_config(self):
        self.assertIn('已加载', await self.manager.reload())
        self.assertEqual(self.manager.current.get('oil.monitor_areas'), ['北京'])
        self.assertIn('无变化', await self.manager.reload())
        self.apply.assert_awaited_once()
        self.assertEqual(self.store.load(self.manager.CACHE, {})['scope'], self.manager.scope)

    async def test_invalid_bootstrap_keeps_local_application_usable(self):
        manager = ConfigurationManager(PluginConfig({'nacos': {
            'enabled': True, 'server_url': 'bad',
        }}), self.store, self.apply)
        await manager.start()
        self.assertIn('HTTPS', await manager.reload())
        self.apply.assert_not_awaited()
        await manager.stop()

    async def test_auto_watcher_has_one_owner_and_stops(self):
        manager = ConfigurationManager(PluginConfig({'nacos': {'enabled': True}}), self.store, self.apply)
        manager.client.fetch = Mock(return_value={})
        await manager.start()
        task = manager._watcher
        await manager.start()
        self.assertIs(manager._watcher, task)
        self.assertFalse(task.done())
        await manager.stop()
        self.assertTrue(task.done())

    async def test_failed_apply_does_not_advance_snapshot_or_cache(self):
        await self.manager.reload()
        version = self.manager.version
        cache = self.store.load(self.manager.CACHE, {})
        self.apply.side_effect = RuntimeError('secret failure')
        self.manager.client.fetch.return_value = {'oil': {'monitor_areas': ['河南']}}
        self.assertNotIn('secret', await self.manager.reload())
        self.assertEqual(self.manager.version, version)
        self.assertEqual(self.store.load(self.manager.CACHE, {}), cache)
        self.assertEqual(self.manager.current.get('oil.monitor_areas'), ['北京'])

    async def test_reload_waits_for_active_command_and_blocks_new_commands(self):
        entered, release, applying, finish = (asyncio.Event() for _ in range(4))

        async def command():
            async with self.manager.operation():
                entered.set()
                await release.wait()

        async def apply(config):
            applying.set()
            await finish.wait()

        self.apply.side_effect = apply
        operation = asyncio.create_task(command())
        await entered.wait()
        reload = asyncio.create_task(self.manager.reload())
        # Wait until replacement has closed the operation gate.
        for _ in range(100):
            if self.manager._changing:
                break
            await asyncio.sleep(.001)
        self.assertTrue(self.manager._changing)
        self.assertFalse(applying.is_set())
        new_command = asyncio.create_task(command())
        release.set()
        await applying.wait()
        await operation
        self.assertFalse(new_command.done())
        finish.set()
        await reload
        await new_command
        self.assertEqual(self.manager._active, 0)

    async def test_start_uses_cache_on_unavailable_server_and_scope_isolated(self):
        await self.manager.reload()
        cached_version = self.manager.version
        other = ConfigurationManager(self.manager.current, self.store, AsyncMock())
        other.client.fetch = Mock(side_effect=ConfigError('无法连接'))
        await other.start()
        self.assertEqual(other.version, cached_version)
        self.assertEqual(other.current.get('oil.monitor_areas'), ['北京'])
        await other.stop()
        local = PluginConfig({'nacos': {'enabled': True, 'auto_reload': False, 'data_id': 'other.json'}})
        third = ConfigurationManager(local, self.store, AsyncMock())
        third.client.fetch = Mock(side_effect=ConfigError('无法连接'))
        await third.start()
        self.assertEqual(third.version, '')
        await third.stop()
