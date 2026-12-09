import tempfile
import unittest
from datetime import datetime
from unittest.mock import Mock, patch

import requests

from plugin.core.storage import JsonFileStore
from plugin.features.dkp.client import DkpClient
from plugin.features.dkp.service import DkpFeature


class DkpTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.store = JsonFileStore(self.temp.name)
        self.uid = '56da159c-18d5-4f6c-a3bb-cbc4ad79a3a9'
        self.payload = [{'user_id': self.uid, 'user_name': '烟雨江南',
                         'main_character_name': 'Pilot', 'total_dkp': 2, 'overall_dkp': 13},
                        {'user_id': 'other', 'total_dkp': 999, 'overall_dkp': 999}]

    async def test_live_query_format_and_no_cache(self):
        with patch('plugin.features.dkp.client.requests.get') as get:
            get.return_value = Mock(status_code=200)
            get.return_value.json.return_value = self.payload
            feature = DkpFeature(DkpClient(token='test', scope_id='scope'), self.store)
            await feature.handle('/DKP ' + self.uid.upper(), 'bot:openid', 'openid')
            with patch('plugin.features.dkp.service.datetime') as clock:
                clock.now.return_value = datetime(2026, 12, 5)
                result = await feature.handle('#DkP', 'bot:openid', 'openid')
            self.assertIn('2026-12', result)
            self.assertIn('本月 DKP：2', result)
            self.assertIn('累计 DKP：13', result)
            await feature.handle('/dkp', 'bot:openid', 'openid')
            self.assertEqual(get.call_count, 2)
            self.assertEqual(get.call_args.args[0], DkpClient.DEFAULT_URL)
            self.assertEqual(get.call_args.kwargs['headers']['Authorization'], 'Bearer test')
            self.assertFalse(get.call_args.kwargs['allow_redirects'])
            self.assertEqual(get.call_args_list[0].kwargs['params'], {'year': 2026, 'month': 12})
            self.assertNotIn('999', result)
            reloaded = DkpFeature(Mock(), self.store)
            self.assertEqual(reloaded.bindings['bot:openid'], self.uid)

    async def test_binding_missing_invalid_and_network_failure(self):
        client = Mock()
        feature = DkpFeature(client, self.store)
        self.assertIn('联盟网站', await feature.handle('/dkp', 'bot:a', 'a'))
        self.assertIn('格式不正确', await feature.handle('/dkp 1718018032', 'bot:a', 'a'))
        client.query.assert_not_called()
        await feature.handle('/dkp ' + self.uid, 'bot:a', 'a')
        self.assertIn('联盟网站', await feature.handle('/dkp', 'bot:b', 'b'))
        client.query.return_value = []
        self.assertIn('暂无', await feature.handle('/dkp', 'bot:a', 'a'))
        client.query.return_value = self.payload
        self.payload[0]['overall_dkp'] = None
        self.assertIn('查询失败', await feature.handle('/dkp', 'bot:a', 'a'))
        client.query.side_effect = requests.Timeout()
        self.assertIn('查询失败', await feature.handle('/dkp', 'bot:a', 'a'))

    def test_bad_auth_and_malformed_api_response(self):
        with patch('plugin.features.dkp.client.requests.get') as get:
            get.return_value = Mock(status_code=200)
            get.return_value.json.return_value = {'unexpected': 'payload'}
            with self.assertRaises(ValueError):
                DkpClient(token='test', scope_id='scope').query(2026, 12)

    async def test_save_failure_does_not_change_binding(self):
        feature = DkpFeature(Mock(), self.store)
        with patch.object(self.store, 'save', side_effect=OSError()):
            self.assertIn('保存失败', await feature.handle('/dkp ' + self.uid, 'bot:a', 'a'))
        self.assertFalse(feature.bindings)

    async def test_auth_expiry_is_actionable_and_sanitized(self):
        client = Mock()
        feature = DkpFeature(client, self.store)
        await feature.handle('/dkp ' + self.uid, 'bot:a', 'a')
        client.query.side_effect = requests.HTTPError('secret', response=Mock(status_code=401))
        reply = await feature.handle('/dkp', 'bot:a', 'a')
        self.assertIn('更新 Token', reply)
        self.assertNotIn('secret', reply)

    async def test_ranking_filters_sorts_ties_and_paginates_without_binding(self):
        client = Mock()
        client.query.return_value = [
            {'main_character_corporation': 'Infinite Stars Consortium',
             'user_name': f'User{i}', 'main_character_name': f'Pilot{i:02d}',
             'total_dkp': 10 if i < 2 else 12 - i, 'overall_dkp': 100 + i}
            for i in reversed(range(12))
        ] + [{'main_character_corporation': 'Other', 'total_dkp': 999}]
        feature = DkpFeature(client, self.store)
        text = await feature.ranking('/DKPRANK')
        self.assertIn('12 人', text)
        self.assertIn('| 排名 | 昵称 | 本月 | 累计 |', text)
        self.assertIn('| 1 | User0 |', text)
        self.assertIn('| 1 | User1 |', text)
        self.assertIn('| 1 | User2 |', text)
        self.assertIn('| 4 | User3 |', text)
        self.assertNotIn('Pilot', text)
        self.assertNotIn('999', text)
        self.assertIn('下一页：/dkprank 2', text)
        text = await feature.ranking('#DkpRank 2')
        self.assertIn('| 11 | User10 |', text)
        self.assertIn('| 12 | User11 |', text)
        self.assertNotIn('User0', text)
        self.assertIn('超出范围', await feature.ranking('/dkprank 3'))
        self.assertIn('页码', await feature.ranking('/dkprank -1'))
        self.assertEqual(client.query.call_count, 3)

    async def test_ranking_empty_invalid_and_expired_token(self):
        client = Mock()
        feature = DkpFeature(client, self.store)
        client.query.return_value = []
        self.assertIn('暂无', await feature.ranking('/dkprank'))
        client.query.return_value = [{'main_character_corporation': 'Infinite Stars Consortium',
                                     'total_dkp': None}]
        self.assertIn('查询失败', await feature.ranking('/dkprank'))
        client.query.side_effect = requests.HTTPError('secret', response=Mock(status_code=403))
        self.assertIn('更新 Token', await feature.ranking('/dkprank'))
