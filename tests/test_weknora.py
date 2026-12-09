import asyncio
import json
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import requests

from plugin.adapters.astrbot.weknora import (
    can_reset,
    conversation_key,
    conversation_title,
    group_question,
    is_unmatched,
    slash_query,
)
from plugin.core.config import PluginConfig
from plugin.core.storage import JsonFileStore
from plugin.features.weknora.client import (
    WeknoraClient,
    WeknoraError,
    WeknoraSessionMissing,
    read_answer,
)
from plugin.features.weknora.service import WeknoraFeature


def stream(*events):
    for kind, content in events:
        yield ('data: ' + json.dumps({'response_type': kind, 'content': content})).encode()
        yield b''


class StreamTests(unittest.TestCase):
    def test_only_answer_is_exposed(self):
        self.assertEqual(read_answer(stream(
            ('thinking', 'private'), ('tool_result', 'internal'),
            ('answer', '你好'), ('answer', '！'), ('complete', ''),
        ), time.monotonic() + 10), '你好！')

    def test_errors_incomplete_empty_and_approval(self):
        for events in [
            [('answer', 'partial')], [('complete', '')],
            [('error', 'secret')], [('tool_approval_required', 'secret')],
            [('mcp_oauth_required', 'secret')],
        ]:
            with self.subTest(events=events), self.assertRaises(WeknoraError) as error:
                read_answer(stream(*events), time.monotonic() + 10)
            self.assertNotIn('secret', str(error.exception))

    def test_malformed_timeout_and_size(self):
        for lines, deadline in [
            ([b'data: broken', b''], time.monotonic() + 10),
            ([b'data: []', b''], time.monotonic() + 10),
            ([b'heartbeat'], time.monotonic() - 1),
            (['x' * 2_000_001], time.monotonic() + 10),
        ]:
            with self.subTest(deadline=deadline), self.assertRaises(WeknoraError):
                read_answer(lines, deadline)


class ClientTests(unittest.TestCase):
    @staticmethod
    def response(status=200, payload=None, lines=None):
        response = Mock(status_code=status)
        response.__enter__ = Mock(return_value=response)
        response.__exit__ = Mock(return_value=False)
        response.headers = {'Content-Type': 'text/event-stream; charset=utf-8'}
        response.json.return_value = payload
        response.iter_lines.return_value = lines
        return response

    def test_agent_request_and_isolation(self):
        with patch('plugin.features.weknora.client.requests.post') as post:
            post.side_effect = [
                self.response(201, {'data': {'id': sid}}) if i % 2 == 0 else
                self.response(lines=stream(('answer', 'ok'), ('complete', '')))
                for i, sid in enumerate(['first', '', 'second', ''])
            ]
            client = WeknoraClient('https://rag.test', 'key', 'agent')
            self.assertEqual(client.ask('one'), 'ok')
            self.assertEqual(client.ask('two'), 'ok')
            self.assertTrue(post.call_args_list[1].args[0].endswith('/agent-chat/first'))
            self.assertTrue(post.call_args_list[3].args[0].endswith('/agent-chat/second'))
            request = post.call_args_list[1].kwargs
            self.assertEqual(request['headers']['X-API-Key'], 'key')
            self.assertEqual(request['json']['agent_id'], 'agent')
            self.assertEqual(request['json']['query'], 'one')
            self.assertEqual(request['params'], {'resource_urls': 'public'})
            self.assertFalse(request['allow_redirects'])

    def test_create_and_rename_title_payloads(self):
        client = WeknoraClient('https://rag.test', 'key', 'agent')
        with patch('plugin.features.weknora.client.requests.post', return_value=self.response(
            201, {'data': {'id': 'session'}},
        )) as post:
            self.assertEqual(client.create_session('QQ-1234567'), 'session')
            self.assertEqual(post.call_args.kwargs['json'], {'title': 'QQ-1234567'})
        with patch('plugin.features.weknora.client.requests.put', return_value=self.response()) as put:
            client.rename_session('session/a', 'Group-123-1234567')
            self.assertTrue(put.call_args.args[0].endswith('/sessions/session%2Fa'))
            self.assertEqual(put.call_args.kwargs['json'], {'title': 'Group-123-1234567'})
        with patch('plugin.features.weknora.client.requests.put', return_value=self.response(404)):
            with self.assertRaises(WeknoraSessionMissing):
                client.rename_session('deleted', 'QQ-1234567')

    def test_existing_session_sends_only_agent_chat_request(self):
        response = self.response(lines=stream(('answer', 'ok'), ('complete', '')))
        with patch('plugin.features.weknora.client.requests.post', return_value=response) as post:
            client = WeknoraClient('https://rag.test', 'key', 'agent')
            self.assertEqual(client.ask('follow-up', 'existing-session'), 'ok')
            post.assert_called_once()
            self.assertTrue(post.call_args.args[0].endswith('/agent-chat/existing-session'))
        with patch('plugin.features.weknora.client.requests.post', return_value=self.response(404)):
            with self.assertRaises(WeknoraSessionMissing):
                client.ask('follow-up', 'deleted-session')

    def test_http_errors_do_not_leak_credentials(self):
        for status in [302, 401, 403, 404, 429, 500]:
            with self.subTest(status=status), patch(
                'plugin.features.weknora.client.requests.post',
                return_value=self.response(status),
            ), self.assertRaises(WeknoraError) as error:
                WeknoraClient('https://rag.test/api/v1', 'secret', 'agent').ask('hi')
            self.assertNotIn('secret', str(error.exception))

    def test_network_error_is_sanitized(self):
        with patch('plugin.features.weknora.client.requests.post', side_effect=requests.Timeout('secret')):
            with self.assertRaises(WeknoraError) as error:
                WeknoraClient('https://rag.test', 'secret', 'agent').ask('hi')
        self.assertNotIn('secret', str(error.exception))


class RoutingTests(unittest.TestCase):
    @staticmethod
    def event(text='/hello', **extras):
        return SimpleNamespace(
            message_str=text, get_extra=lambda key: extras.get(key),
            is_stopped=lambda: False,
        )

    def test_only_slash_and_consumed_prefix(self):
        self.assertEqual(slash_query(self.event('/问题')), '问题')
        self.assertEqual(slash_query(self.event('问题', _consumed_wake_prefix='/')), '问题')
        for text in ['hello', '#hello', '/ ', '.ad']:
            self.assertIsNone(slash_query(self.event(text)))
        self.assertIsNone(slash_query(self.event('hello', _consumed_wake_prefix='#')))
        event = self.event('old-version')
        event.message_obj = SimpleNamespace(message_str='/old-version')
        self.assertEqual(slash_query(event), 'old-version')

    def test_registered_commands_aliases_and_groups_win(self):
        class Command:
            def get_complete_command_names(self):
                return ['info', '用户', 'admin']

        handler = SimpleNamespace(event_filters=[Command()])
        for query in ['info', 'info name', '用户', 'admin unknown', 'info  a']:
            self.assertFalse(is_unmatched(self.event(activated_handlers=[]), query, [handler], (Command,), None))
        self.assertTrue(is_unmatched(self.event(activated_handlers=[]), 'information', [handler], (Command,), None))

    def test_regex_stopped_sent_and_unknown_framework_are_skipped(self):
        regex = type('RegexFilter', (), {})()
        handler = SimpleNamespace(event_filters=[regex], handler=lambda: None)
        event = self.event(activated_handlers=[handler])
        self.assertFalse(is_unmatched(event, 'hi', [], (), None))
        event = self.event(activated_handlers=[])
        event._has_send_oper = True
        self.assertFalse(is_unmatched(event, 'hi', [], (), None))
        event = self.event(activated_handlers=[])
        event.is_stopped = lambda: True
        self.assertFalse(is_unmatched(event, 'hi', [], (), None))
        self.assertFalse(is_unmatched(self.event(), 'hi', [], (), None))


class ServiceTests(unittest.IsolatedAsyncioTestCase):
    async def test_key_env_configuration_and_errors(self):
        feature = WeknoraFeature(PluginConfig({'weknora': {'enabled': True}}))
        with patch.dict('os.environ', {'WEKNORA_API_KEY': ''}):
            self.assertIn('请管理员配置', await feature.ask('hi', 'user'))
        with patch.dict('os.environ', {'WEKNORA_API_KEY': 'key'}), patch(
            'plugin.features.weknora.service.WeknoraClient.ask', return_value='ok',
        ), patch('plugin.features.weknora.service.WeknoraClient.create_session', return_value='session'):

            self.assertEqual(await feature.ask('hi', 'user'), 'ok')
        self.assertEqual(feature._active, 0)
        feature._active = 4
        self.assertIn('正忙', await feature.ask('hi', 'user'))
        self.assertIn('问题过长', await feature.ask('x' * 8001, 'user'))


class ConversationTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = JsonFileStore(self.temp.name)
        self.config = PluginConfig({'weknora': {'enabled': True, 'api_key': 'test-key'}})
        self.client = Mock()
        self.client.create_session.side_effect = [f'session-{i}' for i in range(20)]
        self.client.ask.side_effect = lambda query, sid: f'{sid}: {query}'
        self.factory = patch('plugin.features.weknora.service.WeknoraClient', return_value=self.client)
        # Supply a stable normalized base URL for credential-scope hashing.
        self.client.base_url = 'https://rag.test/api/v1'
        self.factory.start()
        self.addCleanup(self.factory.stop)
        self.feature = WeknoraFeature(self.config, self.store)

    async def test_titles_create_migrate_and_follow_binding_changes(self):
        f = self.feature
        await f.ask('first', 'one', 'QQ-1718018032')
        self.client.create_session.assert_called_once_with('QQ-1718018032')
        await f.ask('again', 'one', 'QQ-1718018032')
        self.client.rename_session.assert_not_called()
        del f.sessions['one']['title']  # v1.13 persisted entry
        await f.ask('migrate', 'one', 'QQ-1718018032')
        self.client.rename_session.assert_called_once_with('session-0', 'QQ-1718018032')
        await f.ask('binding changed', 'one', 'QQ-1234567')
        self.client.rename_session.assert_called_with('session-0', 'QQ-1234567')
        self.assertEqual(self.client.create_session.call_count, 1)

    def test_identity_titles(self):
        event = SimpleNamespace(sender=SimpleNamespace(user_id='openid'))
        self.assertEqual(conversation_title(event, '1718018032'), 'QQ-1718018032')
        event.get_group_id = lambda: 'group-openid'
        self.assertEqual(conversation_title(event, '1718018032'), 'Group-group-openid')
        self.assertEqual(conversation_title(event), 'Group-group-openid')
        event.get_group_id = lambda: ''
        event.message_obj = SimpleNamespace(group_id='12345')
        self.assertEqual(conversation_title(event, '1718018032'), 'Group-12345')

    async def test_reuse_isolation_restart_and_no_idle_expiry(self):
        f = self.feature
        self.assertEqual(await f.ask('first', 'group-a:user-a'), 'session-0: first')
        self.assertEqual(await f.ask('follow-up', 'group-a:user-a'), 'session-0: follow-up')
        self.assertEqual(await f.ask('other', 'group-a:user-b'), 'session-1: other')
        self.assertEqual(await f.ask('other group', 'group-b:user-a'), 'session-2: other group')
        f = WeknoraFeature(self.config, self.store)
        self.assertEqual(await f.ask('after reload', 'group-a:user-a'), 'session-0: after reload')
        f.sessions['group-a:user-a']['used_at'] -= 1801
        self.assertEqual(await f.ask('after idle', 'group-a:user-a'), 'session-0: after idle')
        self.assertEqual(self.client.create_session.call_count, 3)
        self.assertNotIn('test-key', self.store.path(f.FILENAME).read_text())

    async def test_reset_is_local_and_config_change_invalidates_history(self):
        f = self.feature
        await f.ask('hi', 'one')
        await f.ask('hi', 'two')
        self.assertIn('新的 Agent', await f.reset('one'))
        self.assertEqual(await f.ask('hi', 'one'), 'session-2: hi')
        self.assertEqual(await f.ask('hi', 'two'), 'session-1: hi')
        changed = WeknoraFeature(PluginConfig({'weknora': {'api_key': 'changed'}}), self.store)
        self.assertEqual(await changed.ask('hi', 'two'), 'session-1: hi')
        self.assertIn('无法识别', await f.ask('hi', None))
        self.assertIn('无法识别', await f.reset(None))

    async def test_missing_remote_session_requires_explicit_reset(self):
        self.client.ask.side_effect = WeknoraSessionMissing('missing')
        self.assertIn('/new', await self.feature.ask('hi', 'one'))
        self.assertIn('/new', await self.feature.ask('again', 'one'))
        self.assertEqual(self.client.create_session.call_count, 1)
        await self.feature.reset('one')
        self.client.ask.side_effect = lambda query, sid: sid
        self.assertEqual(await self.feature.ask('hi', 'one'), 'session-1')

    async def test_changed_agent_requires_new_and_legacy_scope_migrates(self):
        await self.feature.ask('hi', 'one')
        import hashlib
        self.feature.sessions['one']['scope'] = hashlib.sha256(json.dumps([
            self.client.base_url, 'test-key', self.config.get('weknora.agent_id'),
        ], ensure_ascii=False).encode()).hexdigest()
        await self.feature.ask('migrate', 'one')
        self.assertEqual(self.client.create_session.call_count, 1)
        self.feature.sessions['one']['scope'] = 'other-service'
        self.assertIn('/new', await self.feature.ask('hi', 'one'))
        self.assertEqual(self.client.create_session.call_count, 1)

    def test_reset_permissions_and_speaker_identity(self):
        event = SimpleNamespace(unified_msg_origin='qq:GroupMessage:one',
                                sender=SimpleNamespace(user_id='openid', nickname='Alice', role='member'))
        self.assertFalse(can_reset(event))
        for role in ['owner', 'admin']:
            event.sender.role = role
            self.assertTrue(can_reset(event))
        event.sender.role = 'member'
        event.role = 'admin'
        self.assertTrue(can_reset(event))
        self.assertIn('Alice', group_question(event, 'hi', '1234567'))
        self.assertIn('1234567', group_question(event, 'hi', '1234567'))
        event.unified_msg_origin = 'qq:FriendMessage:openid'
        event.role = 'member'
        self.assertTrue(can_reset(event))
        self.assertEqual(group_question(event, 'hi'), 'hi')

    async def test_queued_turns_and_reset_do_not_overlap(self):
        started, release = threading.Event(), threading.Event()
        calls = []

        def ask(query, sid):
            calls.append((query, sid))
            if query == 'first':
                started.set()
                if not release.wait(3):
                    raise RuntimeError('test timed out')
            return query

        self.client.ask.side_effect = ask
        first = asyncio.create_task(self.feature.ask('first', 'one'))
        self.assertTrue(await asyncio.to_thread(started.wait, 2))
        second = asyncio.create_task(self.feature.ask('second', 'one'))
        await asyncio.sleep(0)
        reset = asyncio.create_task(self.feature.reset('one'))
        await asyncio.sleep(0)
        third = asyncio.create_task(self.feature.ask('third', 'one'))
        await asyncio.sleep(0)
        self.assertEqual(calls, [('first', 'session-0')])
        release.set()
        await asyncio.gather(first, second, reset, third)
        self.assertEqual(calls, [('first', 'session-0'), ('second', 'session-0'), ('third', 'session-1')])
        self.assertFalse(self.feature._queues)

    async def test_cancelled_turn_keeps_lock_until_http_finishes(self):
        started, release = threading.Event(), threading.Event()
        calls = []

        def ask(query, sid):
            calls.append(query)
            if query == 'first':
                started.set()
                release.wait(3)
            return query

        self.client.ask.side_effect = ask
        first = asyncio.create_task(self.feature.ask('first', 'one'))
        self.assertTrue(await asyncio.to_thread(started.wait, 2))
        first.cancel()
        await asyncio.sleep(0)
        second = asyncio.create_task(self.feature.ask('second', 'one'))
        await asyncio.sleep(0)
        self.assertEqual(calls, ['first'])
        release.set()
        with self.assertRaises(asyncio.CancelledError):
            await first
        self.assertEqual(await second, 'second')
        self.assertEqual(calls, ['first', 'second'])

    async def test_instance_origin_and_user_all_isolate_keys(self):
        def event(instance='bot', origin='qq:GroupMessage:one', actor='a'):
            return SimpleNamespace(get_platform_id=lambda: instance,
                                   unified_msg_origin=origin, get_sender_id=lambda: actor)
        key = conversation_key(event())
        self.assertEqual(key, conversation_key(event()))
        self.assertNotEqual(key, conversation_key(event(instance='other')))
        self.assertNotEqual(key, conversation_key(event(origin='qq:GroupMessage:two')))
        self.assertEqual(key, conversation_key(event(actor='b')))
        private = event(origin='qq:FriendMessage:one')
        self.assertNotEqual(conversation_key(private), conversation_key(event(origin='qq:FriendMessage:one', actor='b')))
        self.assertIsNone(conversation_key(event(actor='')))
