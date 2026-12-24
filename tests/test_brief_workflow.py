import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch


class BriefWorkflowTests(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_pending_survives_reopen_and_separates_profiles(self):
        from backend.ai.brief_workflow import pending_briefs
        path = self.root / 'jobs.sqlite'
        self.assertEqual(pending_briefs(path, 'default'), [])
        pending_briefs(path, 'default', 'add', ['a','b','a'])
        pending_briefs(path, 'p2', 'add', ['a'])
        pending_briefs(path, 'default', 'add', ['b','c'])
        self.assertEqual(pending_briefs(path, 'default'), ['a','b','c'])
        pending_briefs(path, 'default', 'remove', ['b'])
        self.assertEqual(pending_briefs(path, 'default'), ['a','c'])
        pending_briefs(path, 'default', 'clear')
        self.assertEqual(pending_briefs(path, 'default'), [])
        self.assertEqual(pending_briefs(path, 'p2'), ['a'])

    def test_backend_batch_reorders_by_item_id_keeps_partial_and_does_not_retry(self):
        from backend.ai.mod_briefs import BriefLibrary
        from backend.ai.brief_workflow import analyze_briefs
        library = BriefLibrary(self.root / 'lib.sqlite')
        rows = [({'package_id':'test.' + str(i), 'path_hash':str(i), 'description':f'Add furniture {i}.'}, {}) for i in range(4)]
        def send(manager, text, instructions, **kwargs):
            items = json.loads(text)['items']
            self.assertEqual(len(items), 4)
            self.assertNotIn('test.', text)
            return {'items':[{'id':item['id'],'translation':'译文'+item['id'],'conflicts':[], 'related':[]}
                             for item in reversed(items[:3])], '_usage':{'tokens':101,'estimated':False}}
        with patch('backend.ai.brief_workflow.request_json', side_effect=send) as ask:
            result = analyze_briefs(library,rows,object())
            self.assertEqual([result[k]['translation'] for k in '012'],['译文0','译文1','译文2'])
            self.assertEqual(result['3']['state'],'partial')
            self.assertEqual(sum(row.get('usage',{}).get('tokens',0) for row in result.values()),101)
            cached = analyze_briefs(library,rows[:3],object())
            self.assertTrue(all(row['state']=='ready' and not row.get('usage',{}).get('tokens') for row in cached.values()))
            self.assertEqual(ask.call_count,1)

    def test_relation_batch_ignores_translation_and_rejects_duplicate_ids(self):
        from backend.ai.mod_briefs import BriefLibrary
        from backend.ai.brief_workflow import analyze_briefs
        library = BriefLibrary(self.root / 'lib.sqlite')
        rows = [({'package_id':'test.'+str(i),'path_hash':str(i),'description':f'需要前置模组 Harmony。扩展内容 {i}。'}, {}) for i in range(2)]
        value = {'items':[{'id':idx,'conflicts':[],'related':['Harmony']} for idx in ('0','1','1')]}
        with patch('backend.ai.brief_workflow.request_json', return_value=value) as ask:
            result = analyze_briefs(library,rows,object())
            self.assertEqual(result['0']['translation'], rows[0][0]['description'])
            self.assertEqual(result['0']['related'][0]['name'], 'Harmony')
            self.assertEqual(result['1']['state'],'partial')
            self.assertNotIn("translation",ask.call_args.args[2])
            ask.assert_called_once()

    def test_batch_transport_errors_are_isolated_and_persisted(self):
        from backend.ai.mod_briefs import BriefLibrary
        from backend.ai.brief_workflow import analyze_briefs
        library = BriefLibrary(self.root / 'lib.sqlite')
        rows = [({'package_id':'test.'+k,'path_hash':k,'description':'Fix graphics '+k}, {}) for k in 'abcd']
        with patch('backend.ai.brief_workflow.request_json', side_effect=TimeoutError()) as ask:
            result = analyze_briefs(library,rows,object())
            self.assertEqual([r['failure_reason'] for r in result.values()],['timeout']*4)
            self.assertEqual(library.status(*rows[0])['state'],'partial')
            ask.assert_called_once()

    def test_malformed_paid_batch_counts_usage_once(self):
        from backend.ai.mod_briefs import BriefLibrary
        from backend.ai.brief_workflow import analyze_briefs
        library = BriefLibrary(self.root / 'lib.sqlite')
        rows = [({'package_id': 'test.' + k, 'path_hash': k, 'description': 'Add chairs ' + k}, {}) for k in 'ab']
        with patch('backend.ai.brief_workflow.request_json', return_value={'_usage': {'tokens': 45, 'estimated': False}}):
            result = analyze_briefs(library, rows, object())
        self.assertEqual(sum(entry['usage']['tokens'] for entry in result.values()), 45)
        self.assertTrue(all(entry['state'] == 'partial' for entry in result.values()))

    def test_game_evidence_api_accepts_only_known_logs_and_focuses_correct_page(self):
        from backend import api
        client=api.API.__new__(api.API)
        client.active_context=SimpleNamespace(profile_id='default')
        path = self.root / 'Player.log'
        path.write_text('Exception: example\n' + 'normal\n'*532,encoding='utf8')
        mgr = Mock()
        mgr.get_log_files_for_root.return_value=[{'name':'Player.log','path':str(path)}]
        mgr._ensure_cache.return_value=[{'raw_lines':[n+1]} for n in range(533)]
        client._resolve_game_log_scope=lambda: (mgr,str(self.root),False,'1.7')
        with patch.object(api.ModDAO,'get_profile_mods',return_value=[]):
            self.assertEqual(client.mod_conflict_logs('../Player.log')['status'],'error')
            res=client.mod_conflict_logs('')
            self.assertEqual(res['data']['filename'],'Player.log')
            self.assertNotIn(str(self.root),str(res['data']))
            self.assertEqual(client.mod_conflict_log_page('Player.log',1)['data'],2)
            self.assertEqual(client.mod_conflict_log_page('Player.log',533)['data'],1)
            self.assertEqual(client.mod_conflict_log_page('Player.log',534)['status'],'error')
