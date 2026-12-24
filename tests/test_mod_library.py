from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from backend.ai.mod_briefs import BriefLibrary, steam_ids
from backend.managers.local_versions import LocalVersions


class BriefTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.db = Path(temp.name) / "briefs.db"
        self.mod = dict(package_id="abc.demo", path_hash="slot", version="1",
                        description="Local", url="https://steamcommunity.com/sharedfiles/filedetails/?id=123456")
        self.info = dict(time_updated=1, description="Incompatible with [url=https://steamcommunity.com/workshop/filedetails/?id=222222]Conflict[/url]. Requires https://steamcommunity.com/sharedfiles/filedetails/?id=333333")
        self.ask = Mock(return_value=dict(translation="中文译文", conflicts=[
            dict(name="Conflict", workshop_id="222222", reason="多余的解释"),
            dict(name="Invented", workshop_id="777777"), dict(name="Not mentioned here")],
            summary="多余的解读", related=[dict(name="Mod Three")]))

    def run_brief(self):
        return BriefLibrary(self.db).generate(self.mod, self.info, self.ask)

    def test_only_translation_and_source_conflicts_in_one_call(self):
        self.info["description"] += "\n" + "The longer text. " * 414
        result = self.run_brief()
        self.assertEqual(result["state"], "ready")
        self.assertEqual(result["translation"], "中文译文")
        self.assertNotIn("summary", result)
        self.assertEqual(result["related"], [])
        self.assertEqual(result["conflicts"], [{"name":"Conflict","workshop_id":"222222","package_id":"",
                                                "evidence":self.info["description"].split(" Requires")[0]}])
        self.ask.assert_called_once()
        self.assertEqual(self.ask.call_args.args[0], self.info["description"].strip())
        self.mod["last_seen_at"] = 9999
        self.assertEqual(self.run_brief()["translation"], result["translation"])
        self.ask.assert_called_once()
        self.info["time_updated"] += 1
        self.assertEqual(BriefLibrary(self.db).status(self.mod, self.info)["state"], "ready")
        self.run_brief()
        self.mod["version"] = "2"
        self.assertTrue(BriefLibrary(self.db).status(self.mod, self.info)["updated"])
        self.run_brief()
        self.assertEqual(self.ask.call_count, 1)

    def test_legacy_cache_keeps_translation_without_old_analysis(self):
        lib = BriefLibrary(self.db)
        cached = self.run_brief()
        cached.update(summary="旧结果",related=[{"name":"多余关联"}])
        lib._save("slot", cached)
        out = self.run_brief()
        self.assertEqual(out["translation"],"中文译文")
        self.assertNotIn("summary",out)
        self.assertEqual(out["related"],[])
        self.ask.assert_called_once()

    def test_script_resolves_links_and_deduplicates_exact_mentions(self):
        self.info["description"] = (
            "Conflicts with [url=https://steamcommunity.com/workshop/filedetails/?id=222222]Mod X[/url]. "
            "Made for [Mod Y](https://steamcommunity.com/sharedfiles/filedetails/?id=333333), also works with demo.core. "
            "More at https://steamcommunity.com/sharedfiles/filedetails/?id=444444."
        )
        self.ask.return_value = {"translation":"翻译内容", "conflicts":["Mod X"],
                                 "related":["Mod X","Mod Y","demo.core","Invented","Mod Y"]}
        result = self.run_brief()
        self.assertEqual(result["conflicts"], [{"name":"Mod X", "workshop_id":"222222","package_id":"",
                                                "evidence":self.info["description"].split(" Made")[0]}])
        self.assertEqual([x["name"] for x in result["related"]], ["Mod Y","demo.core"])
        self.assertEqual(result["related"][0]["workshop_id"],"333333")
        self.assertEqual(result["related"][1]["package_id"],"demo.core")
        self.ask.assert_called_once()

    def test_missing_translation_retries_and_uses_local_if_offline(self):
        self.info = {}
        self.ask.return_value = {"translation":"English only", "conflicts":[]}
        self.assertEqual(self.run_brief()["state"], "partial")
        self.ask.return_value = {"translation":"翻译成功","related":[]}
        self.assertEqual(self.run_brief()["state"],"ready")
        self.assertEqual(self.ask.call_count, 2)
        self.assertEqual(self.ask.call_args.args[0],"Local")
        self.mod["description"] = ""
        self.assertEqual(self.run_brief()["state"], "empty")
        self.assertEqual(self.ask.call_count, 2)

    def test_already_chinese_and_no_conflict_uses_no_model(self):
        self.info = {"description":"为殖民者增加一套木质家具。"}
        self.assertEqual(self.run_brief()["translation"], self.info["description"])
        self.ask.assert_not_called()

    def test_chinese_description_uses_relations_only_and_keeps_text(self):
        self.info['description'] = '本模组与 Combat Extended 冲突，需要 [url=https://steamcommunity.com/sharedfiles/filedetails/?id=333333]Harmony[/url]。'
        self.ask.return_value = {'conflicts': ['Combat Extended'], 'related': ['Harmony']}
        lib = BriefLibrary(self.db)
        lib.attach([self.mod], {'123456': self.info})
        self.assertEqual(self.mod['brief_mode'], 'relations')
        result = self.run_brief()
        self.assertEqual(result['state'], 'ready')
        self.assertEqual(result['translation'], self.info['description'])
        self.assertEqual(result['related'][0]['workshop_id'], '333333')
        self.assertEqual(result['conflicts'][0]['name'], 'Combat Extended')
        self.assertEqual(self.run_brief(), result)
        self.ask.assert_called_once_with(self.info['description'], relations_only=True)

    def test_reuse_translation_only_for_unchanged_source(self):
        lib = BriefLibrary(self.db)
        cached = self.run_brief()
        cached.pop('conflicts')
        cached['summary'] = '过时的摘要'
        lib._save('slot', cached)
        self.ask.reset_mock()
        self.ask.return_value = {'conflicts': ['Conflict'], 'related': []}
        lib.attach([self.mod], {'123456': self.info})
        self.assertEqual(self.mod['brief_mode'], 'relations')
        self.assertNotEqual(self.mod['ai_brief']['state'], 'ready')
        result = self.run_brief()
        self.assertEqual(result['translation'], cached['translation'])
        self.assertEqual(result['conflicts'][0]['workshop_id'], '222222')
        self.assertEqual(result['state'], 'ready')
        self.ask.assert_called_once_with(self.info['description'], fields=['conflicts'])
        self.info['description'] = 'Updated English version. Works with the new add-on.'
        self.ask.return_value = {'translation':'新译文', 'conflicts':[], 'related':[]}
        self.assertEqual(self.run_brief()['translation'], '新译文')
        self.ask.assert_called_with(self.info['description'])

    def test_japanese_and_foreign_descriptions_with_chinese_names_still_translate(self):
        for source in ('増加した装備を使ってください。', 'Changes the graphics of this mod. Compatible with 边缘仙路.'):
            self.info['description'] = source
            lib = BriefLibrary(self.db)
            lib.attach([self.mod], {'123456': self.info})
            self.assertEqual(self.mod['brief_mode'], 'translate')
            self.run_brief()
            self.ask.assert_called_with(source)

    def test_failed_tag_request_does_not_throw_away_the_chinese_description(self):
        self.info['description'] = '需要加载 Harmony，不能同时使用 Example。'
        self.ask.return_value = {'translation':'不应覆盖原文'}
        result = self.run_brief()
        self.assertEqual(result['state'], 'partial')
        self.assertEqual(result['translation'], self.info['description'])
        self.ask.return_value = {'related':['Harmony'], 'conflicts':['Example']}
        self.assertEqual(self.run_brief()['state'], 'ready')
        self.ask.assert_called_with(self.info['description'], relations_only=True)

    def test_relation_prompt_never_asks_for_a_translation(self):
        from backend.ai.mod_briefs import model_request
        from types import SimpleNamespace
        manager = Mock()
        manager._get_llm_kwargs.return_value = {'max_output_tokens':384000}
        manager.llm.completion.return_value = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{}'),finish_reason='stop')])
        manager._message_text.side_effect = str
        manager._split_inline_reasoning_from_content.return_value = ('{"related":[],"conflicts":[]}', '')
        result = model_request(manager)('需要 Harmony', relations_only=True)
        self.assertGreater(result.pop('_usage')['tokens'], 0)
        self.assertEqual(result, {'related': [], 'conflicts': []})
        kwargs = manager.llm.completion.call_args.kwargs
        self.assertNotIn('translation', kwargs['messages'][0]['content'])
        self.assertLessEqual(kwargs['llm_kwargs']['max_output_tokens'], 1024)

    def test_chinese_localization_with_english_attribution(self):
        from backend.ai.mod_briefs import _chinese_description
        self.assertTrue(_chinese_description("Chinese localization of Nice Bill Tab by Mod Author\n这是此模组的简体中文汉化包。需要安装原版才能使用。"))
        self.assertTrue(_chinese_description("PS. This is just a language pack ,you can find main mod by right link.\n原模组的简体中文汉化包，需要安装原版。"))
        self.assertTrue(_chinese_description("This is a Chinese localization of Nice Plants Menu by Andromeda, please subscribe the original mod.\n这是中文汉化，需要原版。"))
        self.assertFalse(_chinese_description("Works with other mods and provides lots of new content.\n汉化见链接。"))

    def test_inventory_verification_reads_cache_including_variants_without_network(self):
        from backend import api
        client = api.API.__new__(api.API)
        client.active_context = object()
        self.run_brief()
        primary = dict(self.mod, path="demo", store="self")
        primary['coexist_workshop_variant'] = dict(primary, path_hash='online', store='workshop')
        core = dict(primary, path_hash='core', source='core', package_id='ludeon.rimworld')
        with patch.object(api, 'DATA_DIR', self.db.parent), \
             patch.object(api.ModDAO,'get_profile_mods',return_value=[primary, core]), \
             patch.object(api,'_brief_details',return_value={'123456': self.info}) as details, \
             patch.object(api,'_attach_local_versions'):
            self.db.rename(self.db.parent / 'mod_briefs.sqlite')
            result = client.mod_brief_inventory.__wrapped__(client)
            self.assertEqual(result['status'], 'success')
            data = result['data']
            self.assertEqual(set(data), {'slot','online'})
            self.assertTrue(data['slot']['ready'])
            self.assertFalse(data['online']['ready'])
            self.assertNotIn('translation', data['slot'])
            self.assertTrue(details.call_args.kwargs['only_cache'])
            primary['version'] = '2'
            changed = client.mod_brief_inventory.__wrapped__(client)['data']
            self.assertNotEqual(data['slot']['revision'], changed['slot']['revision'])
            self.assertTrue(changed['slot']['ready'])

    def test_timeout_persists_a_retryable_reason_and_never_overwrites_a_success(self):
        self.ask.side_effect = TimeoutError("private details")
        failed = self.run_brief()
        self.assertEqual(failed["failure_reason"], "timeout")
        self.assertNotIn("private details", str(failed))
        restored = BriefLibrary(self.db).status(self.mod, self.info)
        self.assertEqual((restored["state"], restored["failure_reason"]), ("partial", "timeout"))
        self.ask.side_effect = None
        self.assertEqual(self.run_brief()["state"], "ready")
        self.ask.side_effect = TimeoutError()
        self.assertNotIn("failure_reason", self.run_brief())
        self.assertEqual(self.ask.call_count, 2)

    def test_reasons_separate_auth_quota_limits_and_item_errors(self):
        from backend.ai.mod_briefs import failure_reason
        for status, expected in [(401,"auth"),(402,"quota"),(429,"rate_limit"),(504,"timeout"),(502,"service")]:
            exc = Exception()
            exc.status_code = status
            self.assertEqual(failure_reason(exc), expected)
        exc = Exception()
        exc.status_code = 429
        exc.code = "insufficient_quota"
        self.assertEqual(failure_reason(exc), "quota")

    def test_brief_timeout_budget_does_not_change_other_completions(self):
        from backend.ai.mod_briefs import model_request
        from backend.ai.ai_gateway import LiteLLMGateway
        gateway = LiteLLMGateway()
        manager = Mock()
        manager._get_llm_kwargs.side_effect = lambda options: {"_rimcrow_provider":"openai_compatible"}
        manager.llm.completion.side_effect = TimeoutError()
        for size, budget in [(100,60),(2800,120),(5800,180)]:
            with self.assertRaises(TimeoutError):
                model_request(manager)("x" * size)
            opts = manager.llm.completion.call_args.kwargs["llm_kwargs"]
            kwargs, meta = gateway._strip_private_meta(opts)
            self.assertEqual(gateway._build_openai_client_kwargs(kwargs,meta)["timeout"],budget)
        self.assertEqual(gateway._build_openai_client_kwargs({}, {"base_url":""})["timeout"],60)

    def test_parallel_jobs_and_single_flight(self):
        from threading import Barrier
        from concurrent.futures import ThreadPoolExecutor
        barrier = Barrier(2, timeout=3)
        def ask(text, **kwargs):
            barrier.wait()
            return {"translation":"翻译结果", "conflicts":[], "related":[]}
        mock = Mock(side_effect=ask)
        def process(key):
            return BriefLibrary(self.db).generate(dict(self.mod, path_hash=key),self.info,mock)
        with ThreadPoolExecutor(max_workers=3) as pool:
            results = list(pool.map(process, ["first","second","first"]))
        self.assertEqual(mock.call_count,2)
        self.assertTrue(all(r["state"] == "ready" for r in results))

    def test_reselecting_analyzed_snapshot_does_not_rebill(self):
        self.mod["local_version_id"] = "a" * 64
        self.run_brief()
        self.mod["local_version_id"] = "b" * 64
        self.assertEqual(BriefLibrary(self.db).status(self.mod, self.info)["state"], "ready")
        self.run_brief()
        self.mod["local_version_id"] = "a" * 64
        self.assertEqual(self.run_brief()["state"], "ready")
        self.assertEqual(self.ask.call_count, 1)

    def test_only_steam_workshop_links(self):
        self.assertEqual(steam_ids("https://steamcommunity.com.invalid/sharedfiles/filedetails/?id=111111 https://example.org/?id=123456"), [])


class VersionTests(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.slot, self.src = root / "Mods" / "Original", root / "Workshop" / "234567"
        for path in (self.slot, self.src):
            (path / "About").mkdir(parents=True)
            (path / "About" / "About.xml").write_text("<ModMetaData><name>Same</name><packageId>Test.A</packageId><modVersion>1</modVersion></ModMetaData>")
        (self.slot / "data").write_text("old")
        (self.src / "data").write_text("new")
        self.lib = LocalVersions(self.slot, "test.a")

    def test_archive_dedup_select_and_rollback(self):
        self.assertEqual(LocalVersions.find(self.slot.parent, "TEST.a"), self.slot)
        self.assertIsNone(LocalVersions.find(self.slot.parent, "TEST.b"))
        self.assertTrue(self.lib.save(self.src))
        self.assertFalse(self.lib.save(self.src))
        self.assertEqual(len(list(self.slot.parent.iterdir())), 1)
        self.assertEqual((self.slot / "data").read_text(), "old")
        items = self.lib.items()
        self.assertEqual(len(items), 2)
        other = next(row["id"] for row in items if not row["current"])
        with self.assertRaises(ValueError):
            self.lib.select("../no", lambda: None)
        with self.assertRaises(RuntimeError):
            self.lib.select(other, Mock(side_effect=RuntimeError()))
        self.assertEqual((self.slot / "data").read_text(), "old")
        self.lib.select(other, lambda: None)
        self.assertEqual((self.slot / "data").read_text(), "new")
        self.assertFalse(self.lib.save(self.src))
        old = next(row["id"] for row in self.lib.items() if not row["current"])
        self.lib.select(old, lambda: None)
        self.assertEqual((self.slot / "data").read_text(), "old")

    def test_different_or_missing_modversion_is_a_single_replacement(self):
        self.lib.save(self.src)
        for version in ("2.1", "", "3.0", ""):
            (self.src / "About" / "About.xml").write_text(f"<ModMetaData><packageId>Test.A</packageId><modVersion>{version}</modVersion></ModMetaData>")
            (self.src / "data").write_text(version or "unversioned")
            self.assertTrue(self.lib.save(self.src))
            self.assertEqual((self.slot / "data").read_text(), version or "unversioned")
            self.assertEqual(self.lib.items(), [])
            self.assertFalse(self.lib.save(self.src))

    def test_real_scanner_api_and_game_lock(self):
        from types import SimpleNamespace
        from peewee import SqliteDatabase
        from backend import api
        from backend.database.dao import ModDAO
        from backend.database.models import ModAsset, UserModData
        from backend.managers.mgr_profile import ProfileContext
        from backend.scanner.mod_scanner import ModScanner

        root = self.slot.parent.parent
        ctx = ProfileContext("test", "1.7", str(root), str(root / "userdata"), False, True, True)
        test_db = SqliteDatabase(":memory:")
        client = api.API.__new__(api.API)
        client.active_context = ctx
        client.game_monitor = SimpleNamespace(is_game_running=True)
        client.scanner = ModScanner(ctx)
        self.addCleanup(client.scanner.executor.shutdown)
        with test_db.bind_ctx([ModAsset, UserModData], bind_refs=False, bind_backrefs=False), test_db, \
                patch("backend.database.dao.db", test_db), patch.object(api, "db", test_db), \
                patch.object(api.settings.config, "workshop_mods_path", str(self.src.parent)), \
                patch.object(api.settings.config, "self_mods_path", str(root / "Storage")), \
                patch.object(api.EventBus, "emit_progress"):
            test_db.create_tables([ModAsset, UserModData])
            data = [client.scanner._process_single_mod(str(p), False, {}, None) for p in (self.slot, self.src)]
            ModDAO.batch_upsert_mods(data)
            key = data[0]["path_hash"]
            transfer = api.API.workspace_transfer_mods.__wrapped__
            for _ in range(2):
                self.assertEqual(transfer(client, [data[1]["path_hash"]], "local", "copy")["status"], "success")
            alt = next(row["id"] for row in self.lib.items() if not row["current"])
            switch = api.API.mod_select_local_version.__wrapped__
            self.assertEqual(switch(client, key, alt, [])["status"], "error")
            client.game_monitor.is_game_running = False
            self.assertEqual(switch(client, key, alt, ["test.a_local"])["status"], "error")
            self.assertEqual((self.slot / "data").read_text(), "old")
            self.assertEqual(switch(client, key, alt, ["test.a_steam"])["status"], "success")
            self.assertEqual((self.slot / "data").read_text(), "new")
            self.assertEqual(ModAsset.get_by_id(key).package_id, "test.a")
            self.assertEqual(len(list(self.slot.parent.iterdir())), 1)

    def test_different_packages_do_not_merge(self):
        (self.src / "About" / "About.xml").write_text("<ModMetaData><name>Same</name><packageId>Test.B</packageId></ModMetaData>")
        with self.assertRaises(ValueError):
            self.lib.save(self.src)
        self.assertEqual(self.lib.items(), [])
