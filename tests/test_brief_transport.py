"""End-to-end coverage of description requests. Both the server and proxy are loopback fakes."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.ai.ai_gateway import LiteLLMGateway
from backend.ai.mod_briefs import BriefLibrary, failure_reason, model_request
from backend.settings import AIConfig, settings


class BriefTransportTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.calls = []
        cls.arrivals = None

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
                cls.calls.append((self.path, body))
                if cls.arrivals is not None:
                    # No response can finish until all expected requests reach the server.
                    try:
                        cls.arrivals.wait()
                    except threading.BrokenBarrierError:
                        self.send_error(503)
                        return
                result = '{"translation":"中文译文","conflicts":[],"related":[]}'
                if "汉化包归属审核员" in json.dumps(body, ensure_ascii=False):
                    result = '{"results":[{"id":0,"decision":"yes"}]}'
                status = 200
                mime = 'application/json'
                if cls.mode == 'reject' and body.get('stream'):
                    status = 400
                    data = json.dumps({'error': {'param': 'stream', 'message': 'Unsupported parameter: stream'}})
                elif cls.mode == 'reject-thinking' and 'thinking' in body:
                    status = 400
                    data = json.dumps({'error': {'param': 'thinking', 'message': 'Unknown parameter: thinking'}})
                elif cls.mode == 'limit':
                    status = 429
                    data = json.dumps({'error': {'message': 'Rate limited'}})
                elif cls.mode == 'responses':
                    data = json.dumps({'output': [{'type': 'message', 'role':'assistant',
                                      'content': [{'type': 'output_text', 'text': result}]}],
                                      'usage': {'input_tokens': 30, 'output_tokens': 12, 'total_tokens': 42}})
                elif cls.mode in ('json', 'reject') or not body.get('stream'):
                    data = json.dumps({'choices': [{'message': {'role': 'assistant', 'content': result},
                                                   'finish_reason': 'stop'}],
                                       'usage': {'prompt_tokens': 8, 'completion_tokens': 10}})
                else:
                    mime = 'text/event-stream'
                    def event(text, end=None):
                        choice = {'index': 0, 'delta': {'content': text}, 'finish_reason': end}
                        return "data: " + json.dumps({'choices': [choice]}) + "\n\n"
                    data = event(None) + event(result[:20])
                    if cls.mode != 'broken':
                        data += event(result[20:]) + event('', cls.mode)
                        if cls.mode == 'stop':
                            data += 'data: {"choices":[],"usage":{"total_tokens":37}}\n\n'
                        data += "data: [DONE]\n\n"
                payload = data.encode()
                self.send_response(status)
                self.send_header('Content-Type', mime)
                self.send_header('Content-Length', str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)

        server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.base = f'http://127.0.0.1:{server.server_port}'
        threading.Thread(target=server.serve_forever, daemon=True).start()
        cls.addClassCleanup(server.server_close)
        cls.addClassCleanup(server.shutdown)

    def setUp(self):
        # Keep the real service out of module collection while the helper tests install their stubs.
        from backend.ai.ai_service import AIManager

        type(self).mode = 'stop'
        self.calls.clear()
        self.config = AIConfig(enabled=True, provider='openai_compatible', model='mock', api_key='offline',
                               base_url=self.base + '/v1', max_output_tokens=384000)
        self.manager = AIManager.__new__(AIManager)
        self.manager.llm = LiteLLMGateway()
        self.manager.llm._ai_proxy_url = Mock(return_value='')
        self.request = model_request(self.manager)
        active = patch.object(settings.config, 'ai', self.config)
        active.start()
        self.addCleanup(active.stop)

    def test_five_separate_briefs_can_reach_the_model_concurrently(self):
        from concurrent.futures import ThreadPoolExecutor
        from types import SimpleNamespace
        from backend import api

        self.config.max_concurrency = 5
        client = api.API.__new__(api.API)
        client.active_context = SimpleNamespace(profile_id='test')
        client.ai_mgr = self.manager
        client._ai_check_enable_with_config = Mock(return_value={'status': 'success'})
        client._library_assets = lambda context, keys: [
            {'path_hash': key, 'package_id': 'parallel.' + key, 'store': 'workshop',
             'description': 'Adds furniture ' + key} for key in keys
        ]
        keys = [str(i) for i in range(5)]
        gate = threading.Barrier(len(keys), timeout=10)
        with TemporaryDirectory() as root, patch.object(api, 'DATA_DIR', Path(root)), \
                patch.object(type(self), 'arrivals', gate):
            with ThreadPoolExecutor(max_workers=len(keys)) as pool:
                results = list(pool.map(lambda key: client.mod_brief_analyze(key, False, 'test'), keys))
            self.assertFalse(gate.broken)
            self.assertEqual([row['data']['state'] for row in results], ['ready'] * len(keys))
            for key in keys:
                self.assertEqual(client.mod_brief_analyze(key, False, 'test')['data']['state'], 'ready')
            self.assertEqual(len(self.calls), len(keys))

    def test_language_link_review_keeps_decision_after_reopening_without_another_request(self):
        from types import SimpleNamespace
        from backend import api
        from backend.mod_localization import LocalizationIndex
        client = api.API.__new__(api.API)
        client.active_context = SimpleNamespace(profile_id="test")
        client.ai_mgr = self.manager
        client._ai_check_enable_with_config = Mock(return_value={"status": "success"})
        with TemporaryDirectory() as root:
            base = Path(root)
            xml = base / 'zh' / 'Languages' / 'ChineseSimplified' / 'Keyed'
            xml.mkdir(parents=True)
            (xml / 'a.xml').write_text('<LanguageData><Text>翻译</Text></LanguageData>', encoding='utf-8')
            rows = [dict(path_hash='a', package_id='a', name='Spaceflight', path=root),
                    dict(path_hash='b', package_id='b', name='Spaceflight 汉化', is_language_pack=True,
                         path=str(base / 'zh'))]
            for step in range(2):
                client._localization = LocalizationIndex(base / "links.sqlite")
                link = client._localization.inventory('test', rows, '1.7', [])['links'][0]
                response = client.mod_localization_review('test', [link['id']])
                self.assertEqual(response['data']['decisions'][link['id']], 'yes')
                self.assertEqual(response['data']['usage'].get('tokens', 0), 37 if not step else 0)
            self.assertEqual(len(self.calls), 1)
            self.assertNotIn(root, json.dumps(self.calls[0]))

    def test_explicit_review_bypasses_ready_cache_only_when_requested(self):
        from types import SimpleNamespace
        from backend import api
        client = api.API.__new__(api.API)
        client.active_context = SimpleNamespace(profile_id="test")
        client.ai_mgr = self.manager
        client._ai_check_enable_with_config = Mock(return_value={"status": "success"})
        client._library_assets = lambda context, keys: [
            dict(path_hash=key, package_id="test." + key, store="workshop",
                 description="Adds a workbench.") for key in keys
        ]
        with TemporaryDirectory() as root, patch.object(api, "DATA_DIR", Path(root)):
            def run(*args):
                return client.mod_brief_analyze("a", False, "test", *args)
            self.assertEqual(run()["data"]["state"], "ready")
            self.assertEqual(run()["data"]["usage"]["tokens"], 0)
            result = run(True)
            self.assertEqual(result["data"]["usage"]["tokens"], 37)
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(client._ai_check_enable_with_config.call_count, 2)
            prompt = self.calls[-1][1]["messages"][0]["content"]
            self.assertIn("conflicts", prompt)
            self.assertIn("related", prompt)
            self.assertNotIn("简体中文译文", prompt)
            self.assertEqual(run()["data"]["usage"]["tokens"], 0)
            client._ai_check_enable_with_config.return_value = {"status": "error", "error_code": "AI.CONFIG.DISABLED"}
            self.assertEqual(run(True)["error_code"], "AI.CONFIG.DISABLED")
            self.assertEqual(run()["data"]["state"], "ready")
            self.assertEqual(len(self.calls), 2)

    def test_proxy_stream_and_budget_for_one_mod(self):
        self.manager.llm._ai_proxy_url.return_value = self.base
        with patch("backend.ai.ai_gateway.logger.debug") as debug:
            result = self.request("private description" + "x" * 7300)
        self.assertEqual(result["translation"], "中文译文")
        self.assertEqual(result["_usage"], {"tokens": 37, "estimated": False})
        self.assertNotIn("private description", str(debug.call_args_list))
        (path, body), = self.calls
        self.assertEqual(path, self.base + '/v1/chat/completions')
        self.assertTrue(body["stream"])
        self.assertNotIn("proxy_url", body)
        self.assertTrue(4096 < body["max_tokens"] <= 16384)
        self.assertEqual(self.manager.llm.build_kwargs()["max_output_tokens"], 384000)

    def test_brief_explicitly_disables_thinking_on_routed_deepseek_only(self):
        self.config.model = 'opendesign/deepseek-v4.1-flash-eco'
        self.config.base_url = 'http://compatible.invalid/v1'
        self.manager.llm._ai_proxy_url.return_value = self.base
        self.assertEqual(self.request('Example')['translation'], '中文译文')
        (_, body), = self.calls
        self.assertEqual(body['thinking'], {'type': 'disabled'})
        self.assertNotIn('reasoning_effort', body)
        self.assertTrue(body['stream'])
        # The user's normal chat keeps its vendor-specific defaults.
        self.manager.llm.completion(messages=[{'role':'user','content':'hi'}],
                                    llm_kwargs=self.manager.llm.build_kwargs())
        self.assertNotIn('thinking', self.calls[-1][1])
        self.assertFalse(self.calls[-1][1]['stream'])

    def test_only_drop_explicitly_rejected_thinking_parameter(self):
        self.config.model = 'opendesign/deepseek-v4.1-flash-eco'
        self.config.base_url = 'http://compatible.invalid/v1'
        self.manager.llm._ai_proxy_url.return_value = self.base
        type(self).mode = 'reject-thinking'
        self.assertEqual(self.request('Example')['translation'], '中文译文')
        (_, first), (_, second) = self.calls
        self.assertEqual(first.pop('thinking'), {'type': 'disabled'})
        self.assertEqual(first, second)

    def test_no_proxy_override_and_json_ignoring_stream(self):
        type(self).mode = "json"
        self.config.max_output_tokens = 800
        result = self.request("Hello")
        self.assertEqual(result["translation"], "中文译文")
        self.assertEqual(result["_usage"], {"tokens": 18, "estimated": False})
        (path, body), = self.calls
        self.assertEqual(path, '/v1/chat/completions')
        self.assertTrue(body["stream"])
        self.assertEqual(body["max_tokens"], 800)

    def test_preflight_rejection_is_the_only_stream_downgrade(self):
        type(self).mode = "reject"
        self.assertEqual(self.request("Hello")["translation"], "中文译文")
        self.assertEqual([b["stream"] for _, b in self.calls], [True, False])

    def test_preserve_explicit_responses_endpoint(self):
        type(self).mode = "responses"
        self.config.endpoint_mode = "responses"
        result = self.request("Hello")
        self.assertEqual(result["translation"], "中文译文")
        self.assertEqual(result["_usage"], {"tokens": 42, "estimated": False})
        (path, body), = self.calls
        self.assertEqual(path, '/v1/responses')
        self.assertFalse(body.get("stream"))

    def test_no_silent_partial_translation_or_rebilling(self):
        for mode, reason in [('broken', 'network'), ('length', 'length'),
                             ('content_filter', 'blocked'), ('limit', 'rate_limit')]:
            with self.subTest(mode=mode):
                type(self).mode = mode
                self.calls.clear()
                with self.assertRaises(Exception) as err:
                    self.request("A full description")
                self.assertEqual(failure_reason(err.exception), reason)
                self.assertEqual(len(self.calls), 1)

    def test_failure_details_survive_restart_without_provider_messages(self):
        type(self).mode = 'limit'
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'library.db'
            mod = dict(path_hash='item', package_id='single', description='Original')
            BriefLibrary(path).generate(mod, {}, self.request)
            record = BriefLibrary(path).status(mod, {})
            self.assertEqual(record["failure_http"], 429)
            self.assertGreaterEqual(record["failure_ms"], 0)
            self.assertNotIn("Rate limited", str(record))

    def test_restore_unique_workshop_link_on_corresponding_line_only(self):
        from backend.ai.mod_briefs import _restore_steam_links
        link = '[url=https://steamcommunity.com/sharedfiles/filedetails/?id=1949064302]EPOE[/url]'
        original = 'Works with ' + link + '\nEPOE note'
        translated = '支持 EPOE\nEPOE 说明'
        restored = '支持 ' + link + '\nEPOE 说明'
        self.assertEqual(_restore_steam_links(original, translated), restored)
        self.assertEqual(_restore_steam_links(original, restored), restored)
        self.assertEqual(_restore_steam_links(original, '支持 EPOE 和 EPOE'), '支持 EPOE 和 EPOE')
        self.assertEqual(_restore_steam_links(link, '支持 EPOE 和 EPOE'), '支持 EPOE 和 EPOE')

    def test_updated_source_drops_previous_progress(self):
        with TemporaryDirectory() as folder:
            lib = BriefLibrary(Path(folder) / 'library.db')
            mod = dict(path_hash='slot', package_id='single', description="Long description.\n" * 810)
            ask = Mock(side_effect=[{'translation': '旧译文', 'conflicts': [], 'related': []}, TimeoutError()])
            self.assertIn('resume', lib.generate(mod, {}, ask))
            mod.update(description='Changed description')
            ask.side_effect = None
            ask.return_value = {'translation': '新译文', 'conflicts': [], 'related': []}
            result = lib.generate(mod, {}, ask)
            self.assertEqual(result['translation'], '新译文')
            self.assertNotIn('resume', result)

    def test_manual_retry_splits_timed_out_item_and_resumes(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / 'library.db'
            text = ("Long description.\n" * 406).strip()
            mod = dict(path_hash='slot', package_id='single', description=text)
            ask = Mock(side_effect=[TimeoutError(), {'translation': '开头', 'conflicts': [], 'related': []}, TimeoutError()])
            def run():
                return BriefLibrary(path).generate(mod, {}, ask)
            self.assertEqual(run()['failure_reason'], 'timeout')
            self.assertEqual(ask.call_count, 1)
            self.assertEqual(run()['failure_reason'], 'timeout')
            start = ask.call_args_list[1].args[0]
            self.assertLessEqual(len(start), 2400)
            ask.reset_mock()
            ask.side_effect = None
            ask.return_value = {'translation': '后文', 'conflicts': [], 'related': []}
            result = run()
            self.assertEqual(result['state'], 'ready')
            self.assertTrue(result['translation'].startswith('开头\n'))
            self.assertEqual(start + ''.join(c.args[0] for c in ask.call_args_list), text)
            ask.reset_mock()
            self.assertEqual(run(), result)
            ask.assert_not_called()
