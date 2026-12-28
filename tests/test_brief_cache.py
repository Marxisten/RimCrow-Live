"""Incremental Mod descriptions, using only synthetic input and a temporary cache."""
import json
from types import SimpleNamespace
from unittest.mock import Mock, call

import pytest

from backend.ai import mod_briefs as briefs


@pytest.fixture
def mod():
    return dict(path_hash="slot", package_id="test.demo", version="1",
                description="Requires Harmony. Incompatible with Combat Extended.")


@pytest.fixture
def library(tmp_path):
    return briefs.BriefLibrary(tmp_path / "briefs.sqlite")


def complete():
    return dict(translation="需要 Harmony，与 Combat Extended 不兼容。",
                conflicts=["Combat Extended"], related=["Harmony"])


@pytest.mark.parametrize("missing", ["translation", "conflicts", "related"])
def test_retry_exactly_one_missing_field_across_restart(library, mod, missing):
    partial = complete()
    expected = partial.pop(missing)
    ask = Mock(side_effect=[partial, {missing: expected}])
    out = library.generate(mod, {}, ask)
    assert out["state"] == "partial"
    assert out["steps"] == {key: key != missing for key in complete()}
    assert missing not in out
    reopened = briefs.BriefLibrary(library.path)
    state = reopened.status(mod, {})
    assert out["steps"] == state["steps"]
    task = briefs.brief_task(mod, {}, state)
    assert task["fields"] == [missing]
    assert task["mode"] == ("translate" if missing == "translation" else "relations")
    assert not task["short"]
    result = reopened.generate(mod, {}, ask)
    assert result["state"] == "ready" and all(result["steps"].values())
    assert result["translation"] == complete()["translation"]
    assert result["conflicts"][0]["name"] == "Combat Extended"
    assert result["related"][0]["name"] == "Harmony"
    assert "failure_reason" not in result
    assert ask.call_args_list == [call(mod["description"]), call(mod["description"], fields=[missing])]


def test_empty_is_complete_and_invalid_translation_retries_without_relations(library, mod):
    ask = Mock(side_effect=[dict(translation="English only", conflicts=[], related=[]),
                           dict(translation="中文", conflicts=["Combat Extended"], related=["Harmony"])])
    first = library.generate(mod, {}, ask)
    assert first["steps"] == dict(translation=False, conflicts=True, related=True)
    assert first["failure_reason"] == "language"
    second = library.generate(mod, {}, ask)
    ask.assert_called_with(mod["description"], fields=["translation"])
    assert second["state"] == "ready"
    assert second["conflicts"] == second["related"] == []


def test_partial_retry_and_metadata_update_keep_previous_work(library, mod):
    ask = Mock(side_effect=[dict(translation="已有译文"), TimeoutError("private"), dict(conflicts=[], related=[])])
    assert library.generate(mod, {}, ask)["state"] == "partial"
    mod["version"] = "2"
    result = library.generate(mod, {}, ask)
    assert result["translation"] == "已有译文"
    assert result["updated"]
    assert result["steps"] == dict(translation=True, conflicts=False, related=False)
    assert result["failure_reason"] == "timeout"
    assert "private" not in str(result)
    assert library.generate(mod, {}, ask)["state"] == "ready"
    assert ask.call_args_list[-2:] == [call(mod["description"], relations_only=True)] * 2


def test_long_partial_retry_resumes_each_field_separately(library, mod):
    mod["description"] = "Long description.\n" * 710 + "Incompatible with Combat Extended."
    ask = Mock(side_effect=[
        dict(translation="译文一", conflicts=[], related=[], _usage={"tokens": 200, "estimated": False}),
        dict(translation="译文二", conflicts=["Combat Extended"], _usage={"tokens": 50, "estimated": True}),
        dict(related=[], _usage={"tokens": 7, "estimated": False}),
    ])
    partial = library.generate(mod, {}, ask)
    assert partial["steps"] == dict(translation=True, conflicts=True, related=False)
    assert partial["usage"] == dict(tokens=250, estimated=True)
    assert partial["translation"] == "译文一\n译文二"
    retry = briefs.BriefLibrary(library.path).generate(mod, {}, ask)
    assert retry["state"] == "ready"
    assert retry["usage"] == dict(tokens=7, estimated=False)
    assert retry["conflicts"][0]["name"] == "Combat Extended"
    assert "resume" not in retry
    assert ask.call_args_list[-1] == call(ask.call_args_list[1].args[0], fields=["related"])


def test_usage_only_charged_once(library, mod):
    ask = Mock(return_value=dict(complete(), _usage={"tokens": 1234, "estimated": False}))
    assert library.generate(mod, {}, ask)["usage"] == dict(tokens=1234, estimated=False)
    cached = library._load(["slot"])["slot"]
    assert "usage" not in cached and "_usage" not in cached
    assert library.generate(mod, {}, ask)["usage"] == dict(tokens=0, estimated=False)
    assert library.status(mod, {})["usage"] == dict(tokens=0, estimated=False)
    ask.assert_called_once()


def test_manual_recheck_replaces_both_relations_without_translating_again(library, mod):
    old = library.generate(mod, {}, Mock(return_value=complete()))
    ask = Mock(return_value=dict(conflicts=[], related=[], _usage={"tokens": 64, "estimated": False}))
    out = library.generate(mod, {}, ask, recheck=True)
    ask.assert_called_once_with(mod["description"], relations_only=True)
    assert out["state"] == "ready" and out["translation"] == old["translation"]
    assert out["usage"]["tokens"] == 64
    reopened = briefs.BriefLibrary(library.path)
    cached = reopened.generate(mod, {}, ask)
    assert ask.call_count == 1 and cached["usage"]["tokens"] == 0
    assert cached["conflicts"] == cached["related"] == []
    assert cached["translation"] == old["translation"]


@pytest.mark.parametrize("reply", [TimeoutError("offline"), {"conflicts": []}, {"_review_failed": True}])
def test_failed_manual_recheck_leaves_good_record_intact(library, mod, reply):
    mod["local_version_id"] = "abc"
    library.generate(mod, {}, Mock(return_value=complete()))
    before = library._load(["slot", "slot#abc"])
    ask = Mock(side_effect=[reply])
    result = library.generate(mod, {}, ask, recheck=True)
    assert result["state"] == "partial" and result["retained"]
    assert result["failure_reason"] in ("timeout", "invalid", "review")
    assert library._load(["slot", "slot#abc"]) == before
    assert library.status(mod, {})["state"] == "ready"


def test_explicit_review_even_for_plain_chinese_but_not_on_cache_read(library, mod):
    mod["description"] = "提升运行速度。"
    ask = Mock(return_value=dict(conflicts=[], related=[]))
    assert library.generate(mod, {}, ask)["state"] == "ready"
    ask.assert_not_called()
    assert library.generate(mod, {}, ask, recheck=True)["state"] == "ready"
    ask.assert_called_once_with(mod["description"], relations_only=True)


def test_recheck_changed_source_requires_fresh_translation(library, mod):
    library.generate(mod, {}, Mock(return_value=complete()))
    mod["description"] = "A new feature."
    ask = Mock(return_value=dict(conflicts=[], related=[], translation="新增功能。"))
    result = library.generate(mod, {}, ask, recheck=True)
    ask.assert_called_once_with(mod["description"])
    assert result["translation"] == "新增功能。"


def test_legacy_ready_data_reused_and_conflicts_gain_verbatim_evidence(library, mod):
    library._save("slot", dict(complete(), state="ready", summary="旧分析", revision="old", remote="",
                               source_text=mod["description"], source="local"))
    result = library.generate(mod, {}, None)
    assert result["state"] == "ready" and all(result["steps"].values())
    assert "summary" not in result
    assert result["translation"] == complete()["translation"]
    assert result["conflicts"][0]["evidence"] == "Incompatible with Combat Extended."


def test_only_normal_loading_baselines_legacy_metadata_without_retranslation(library, mod):
    cached = dict(complete(), state="ready", summary="旧分析", revision="old", remote="",
                  source_text=mod["description"], source="local")
    library._save("slot", cached)
    assert library.status(mod, {})["state"] == "ready"
    library.attach([mod], {})
    assert library._load(["slot"])["slot"] == cached
    library.attach([mod], {}, migrate=True)
    migrated = library._load(["slot"])["slot"]
    assert migrated["metadata_revision"]
    assert migrated["steps"] == dict(translation=True, conflicts=True, related=True)
    assert "summary" not in migrated and "usage" not in migrated
    assert not library.status(mod, {})["updated"]
    mod["dependencies_mods"] = [{"package_id": "changed.dependency"}]
    reopened = briefs.BriefLibrary(library.path)
    result = reopened.generate(mod, {}, None)
    assert result["updated"] and result["state"] == "ready"
    assert result["translation"] == cached["translation"]


def test_loading_old_snapshot_must_not_overwrite_a_concurrent_success(library, mod, monkeypatch):
    library._save("slot", dict(state="partial", revision="old", source_text=mod["description"]))
    saved = library._load(["slot"])
    result = library.generate(mod, {}, Mock(return_value=complete()))
    assert result["state"] == "ready"
    monkeypatch.setattr(library, "_load", lambda keys: saved)
    library.attach([mod], {}, migrate=True)
    assert briefs.BriefLibrary(library.path).status(mod, {})["state"] == "ready"


def test_file_changes_and_steam_timestamp_do_not_invalidate_text_or_mark_update(library, mod):
    mod["workshop_id"] = "123456"
    info = dict(description="Requires Harmony.", time_updated=45)
    ask = Mock(return_value=complete())
    library.generate(mod, info, ask)
    library.attach([mod], {"123456": info})
    initial = mod["brief_revision"]
    mod.update(file_size=12345, file_modify_time=100, mod_update_time=12, last_seen_at=999,
               local_version_id="another-snapshot", file_stats={"dll": 5, "textures": 100})
    info["time_updated"] = 99999
    library.attach([mod], {"123456": info})
    assert mod["brief_revision"] == initial
    assert mod["ai_brief"]["state"] == "ready" and not mod["ai_brief"]["updated"]
    assert not library.generate(mod, info, ask)["updated"]
    ask.assert_called_once()


@pytest.mark.parametrize("change", [
    {"version": "2"}, {"supported_versions": ["1.7"]},
    {"dependencies_mods": [{"package_id": "changed.dependency"}]},
    {"incompatible_mods": [{"package_id": "different.mod"}]},
])
def test_metadata_changes_mark_reuse_and_description_change_invalidates(library, mod, change):
    ask = Mock(return_value=complete())
    library.generate(mod, {}, ask)
    library.attach([mod], {})
    initial = mod["brief_revision"]
    mod.update(change)
    library.attach([mod], {})
    assert mod["brief_revision"] != initial
    assert mod["ai_brief"]["state"] == "ready" and mod["ai_brief"]["updated"]
    assert library.generate(mod, {}, ask)["updated"]
    assert briefs.BriefLibrary(library.path).status(mod, {})["updated"]
    ask.assert_called_once()
    mod["description"] = "Updated English description."
    state = library.status(mod, {})
    assert state["state"] == "updated" and not any(state["steps"].values())
    assert "translation" not in state
    assert library.generate(mod, {}, ask)["state"] == "ready"
    assert ask.call_count == 2


def test_cached_steam_is_preferred_offline_and_local_only_changes_take_effect(library, mod):
    mod["workshop_id"] = "123456"
    info = {"description": "Steam text.\r\nLine 2."}
    ask = Mock(return_value=complete())
    library.generate(mod, info, ask)
    mod["description"] = "Changed local while Workshop text is unchanged."
    assert library.generate(mod, {}, ask)["state"] == "ready"
    assert library.generate(mod, {"description": " Steam text.\nLine 2. "}, ask)["state"] == "ready"
    ask.assert_called_once()
    mod["workshop_id"] = "654321"
    library.generate(mod, {}, ask)
    ask.assert_called_with(mod["description"])
    assert ask.call_count == 2


@pytest.mark.parametrize("text, short, risk", [
    ("New weapons.", True, False),
    ("x" * 500, True, False),
    ("x" * 501, False, False),
    ("[url=https://example.com]Reference[/url]", False, False),
    ("Compatible with Harmony.", True, False),
    ("Incompatible with Harmony.", False, True),
    ("Not compatible with Harmony.", False, True),
    ("No known conflicts.", False, False),
    ("不能与 Harmony 同时使用。", False, True),
    ("与 Harmony 不兼容。", False, True),
    ("为殖民者增加一套木质家具。", False, False),
])
def test_short_and_risk_hints_match_batch_planner(library, mod, text, short, risk):
    mod["description"] = text
    library.attach([mod], {})
    task = briefs.brief_task(mod, {}, mod["ai_brief"])
    assert task["short"] == mod["brief_short"] == short
    assert task["risk"] == mod["brief_risk"] == risk
    if text.startswith("为殖民者"):
        assert task["mode"] == "local" and task["fields"] == []


LIST = """[h2]Incompatible with:[/h2]
[*] Advanced Armor in Vanilla Combat Reloaded - only with Advanced Armor enabled
[*] Yayo's Combat advanced armor - ditto
[*] Thick Armor - included similar effect
[*] CE - somewhat obvious
[*] Peace - works after the update
[/list]
[h2]Compatible with:[/h2]
[list][*] Big and Small[*] VFE Pirates[*] Last Stand - breaks saves when installed with this mod[/list]
[h2]Credits[/h2]
[*] Another Pack
"""


def checked_reply():
    return dict(conflicts=[], related=[], checks=[
        dict(id=1, kind="conditional", name="Vanilla Combat Reloaded", condition="开启 Advanced Armor 时"),
        dict(id=2, kind="conditional", name="Yayo's Combat", condition="开启高级护甲时"),
        dict(id=3, kind="conflict", name="Thick Armor"),
        dict(id=4, kind="conflict", name="CE"),
        dict(id=5, kind="compatible", name="Peace"),
        dict(id=6, kind="compatible", name="Big and Small"),
        dict(id=7, kind="compatible", name="VFE Pirates"),
        dict(id=8, kind="conflict", name="Last Stand"),
    ])


def test_ai_verdict_overrides_list_heading_and_keeps_only_source_proof(library, mod):
    mod["description"] = LIST
    manager = fake_manager(dict(checked_reply(), translation="中文译文"))
    result = library.generate(mod, {}, briefs.model_request(manager))
    assert result["state"] == "ready"
    assert [row["name"] for row in result["conflicts"]] == [
        "Vanilla Combat Reloaded", "Yayo's Combat", "Thick Armor", "CE", "Last Stand"]
    assert result["conflicts"][0]["condition"] == "开启 Advanced Armor 时"
    assert [row["name"] for row in result["related"]] == ["Peace", "Big and Small", "VFE Pirates"]
    assert all(row["relation"] == "compatible" for row in result["related"])
    assert all(row["name"] in row["evidence"] and row["evidence"] in LIST
               for row in result["conflicts"] + result["related"])
    payload = json.loads(manager.llm.completion.call_args.kwargs["messages"][1]["content"])
    assert payload["description"] == LIST.strip()
    assert [row["id"] for row in payload["rows"]] == list(range(1, 9))
    assert not any("kind" in row for row in payload["rows"])


@pytest.mark.parametrize("bad", ["absent", "omitted", "duplicate", "fabricated", "wrong_line"])
def test_incomplete_verdicts_keep_translation_and_retry_only_relations(library, mod, bad):
    mod["description"] = LIST
    reply = dict(checked_reply(), translation="保留的译文")
    rows = reply["checks"]
    if bad == "absent":
        del reply["checks"]
    elif bad == "omitted":
        rows.pop()
    elif bad == "duplicate":
        rows.append(rows[0])
    elif bad == "fabricated":
        rows[2]["name"] = "Invented Mod"
    else:
        rows[2]["name"] = "Big and Small"
    result = library.generate(mod, {}, briefs.model_request(fake_manager(reply)))
    assert result["state"] == "partial" and result["failure_reason"] == "review"
    assert result["steps"] == dict(translation=True, conflicts=False, related=False)
    reviewer = fake_manager(checked_reply())
    fixed = library.generate(mod, {}, briefs.model_request(reviewer))
    assert fixed["translation"] == "保留的译文" and fixed["state"] == "ready"
    assert '"translation"' not in reviewer.llm.completion.call_args.kwargs["messages"][0]["content"]
    library.generate(mod, {}, briefs.model_request(reviewer))
    reviewer.llm.completion.assert_called_once()


def test_only_old_list_cache_needs_one_ai_review_without_retranslation(library, mod):
    mod["description"] = LIST
    old = dict(source_text=LIST.strip(), source="local", translation="保留的译文", state="ready",
               steps=dict(translation=True, conflicts=True, related=True), conflicts=[{"name":"CE"}], related=[])
    library._save("slot", old)
    library.attach([mod], {}, migrate=True)
    assert mod["ai_brief"]["state"] == "review" and mod["brief_mode"] == "relations"
    assert mod["ai_brief"]["translation"] == "保留的译文"
    assert library._load(["slot"])["slot"] == old
    manager = fake_manager(checked_reply())
    reviewed = library.generate(mod, {}, briefs.model_request(manager))
    assert reviewed["state"] == "ready" and len(reviewed["conflicts"]) == 5
    assert library.status(mod, {})["state"] == "ready"
    assert '"translation"' not in manager.llm.completion.call_args.kwargs["messages"][0]["content"]


def test_recovered_translation_preserves_validated_list_evidence(library, mod):
    mod["description"] = LIST
    result = library.generate(mod, {}, briefs.model_request(fake_manager(checked_reply())))
    assert result["state"] == "partial" and result["steps"]["conflicts"]
    reviewer = fake_manager({"translation": "重试成功的译文"})
    finished = library.generate(mod, {}, briefs.model_request(reviewer))
    assert finished["state"] == "ready"
    assert finished["conflicts"] == result["conflicts"]
    assert finished["related"] == result["related"]


def test_list_index_does_not_promote_release_notes_or_interpret_titles():
    source = ("[h2]更新日志[/h2]\n[*]适配游戏 1.7 版本。\n[*]优化开销\n"
              "[h2]兼容性[/h2]\n[list][*]Alpha[*]Beta[/list]\nKnown issues:\n- Gamma\nCredits:\n- Name")
    assert [row["item"] for row in briefs.review_rows(source)] == ["Alpha", "Beta", "Gamma"]


def test_ai_judges_non_keyword_disagreement_with_verifiable_quote(library, mod):
    mod["description"] = "When installed together, Sun Pack silently wipes our saves. Rain Pack is supported."
    reply = dict(translation="译文", conflicts=[
        dict(name="Sun Pack", quote="Sun Pack silently wipes our saves."),
        dict(name="Rain Pack", quote="Rain Pack crashes the game."),
    ], related=[dict(name="Rain Pack", relation="compatible", quote="Rain Pack is supported.")])
    item = library.generate(mod, {}, briefs.model_request(fake_manager(reply)))
    assert [r["name"] for r in item["conflicts"]] == ["Sun Pack"]
    assert item["related"][0]["relation"] == "compatible"


def test_conflict_evidence_never_comes_from_the_model(library, mod):
    mod["description"] = "No conflicts with Harmony.\nIncompatible with Combat Extended.\nWorks with Example."
    ask = Mock(return_value=dict(translation="中文", related=["Harmony", "Example"], conflicts=[
        {"name": "Combat Extended", "evidence": "invented"}, "Harmony", "Example", "Unknown"]))
    result = library.generate(mod, {}, ask)
    assert [x["name"] for x in result["conflicts"]] == ["Combat Extended"]
    assert result["conflicts"][0]["evidence"] == "Incompatible with Combat Extended."
    assert [x["name"] for x in result["related"]] == ["Harmony", "Example"]


def fake_manager(out):
    manager = Mock()
    manager._get_llm_kwargs.return_value = {"max_output_tokens": 384000}
    content = json.dumps(out)
    choice = SimpleNamespace(message=SimpleNamespace(content=content), finish_reason="stop")
    manager.llm.completion.return_value = SimpleNamespace(choices=[choice])
    manager._message_text.side_effect = str
    manager._split_inline_reasoning_from_content.side_effect = lambda raw: (raw, "")
    manager._extract_json_from_text.side_effect = json.loads
    return manager


@pytest.mark.parametrize("missing", ["translation", "conflicts", "related"])
def test_prompt_requests_only_missing_field(missing):
    manager = fake_manager({missing: complete()[missing]})
    result = briefs.model_request(manager)("Original", fields=[missing])
    assert result[missing] == complete()[missing]
    request = manager.llm.completion.call_args.kwargs
    prompt = request["messages"][0]["content"]
    assert missing in prompt
    assert not any(name in prompt for name in complete() if name != missing)
    assert request["llm_kwargs"]["_rimcrow_buffered_stream"] is not None


def test_batch_helper_consumes_top_level_object_and_ignores_injected_usage():
    manager = fake_manager({"items": [complete()], "_usage": {"tokens": 1, "estimated": False}})
    data = briefs.request_json(manager, "x" * 2024, "批量翻译")
    assert data["items"] == [complete()]
    assert data["_usage"]["estimated"] and data["_usage"]["tokens"] > 500
    opts = manager.llm.completion.call_args.kwargs["llm_kwargs"]
    assert 3000 < opts["max_output_tokens"] < 8192
    manager._get_llm_kwargs.assert_called_once_with({"enable_reasoning": False, "temperature": 0.1})


def test_partial_model_answer_survives_missing_translation(library, mod):
    manager = fake_manager({"related": ["Harmony"], "conflicts": []})
    result = library.generate(mod, {}, briefs.model_request(manager))
    assert result["steps"] == dict(translation=False, conflicts=True, related=True)
    assert result["usage"]["tokens"] > 0 and result["usage"]["estimated"]


def test_plain_callable_accepts_both_missing_relations(library, mod):
    mod["description"] = "需要 Harmony。"
    result = library.generate(mod, {}, lambda text: dict(conflicts=[], related=["Harmony"]))
    assert result["state"] == "ready"
    assert result["related"][0]["name"] == "Harmony"


def test_first_part_incomplete_only_reasks_missing_field_then_continues(library, mod):
    mod["description"] = "Requires Harmony.\n" + "Long description.\n" * 710 + "Conflicts with Example."
    ask = Mock(side_effect=[
        dict(translation="前文", related=[{"name": "Harmony", "reason": "分析内容"}]),
        dict(conflicts=[]),
        dict(translation="后文", conflicts=["Example"], related=[]),
    ])
    result = library.generate(mod, {}, ask)
    assert result["state"] == "partial"
    assert "分析内容" not in str(library._load(["slot"]))
    retry = briefs.BriefLibrary(library.path).generate(mod, {}, ask)
    assert retry["state"] == "ready"
    assert retry["translation"] == "前文\n后文"
    assert retry["conflicts"][0]["name"] == "Example"
    assert retry["related"][0]["name"] == "Harmony"
    start = ask.call_args_list[0].args[0]
    assert ask.call_args_list[1] == call(start, fields=["conflicts"])
    assert ask.call_args_list[2] == call(mod["description"][len(start):])


@pytest.mark.parametrize("source", [
    "Requires Alpha, but incompatible with Beta.",
    "Incompatible with Beta, compatible with Alpha.",
    "需要 Alpha，与 Beta 不兼容。",
    "不能与 Beta 共用，需要 Alpha。",
    "Conflicts:\n- Beta\n\nWorks with Alpha.",
    "Requires Alpha. Not compatible with BetaExtra. Conflicts with Beta.",
])
def test_conflicts_require_matching_negative_statement(library, mod, source):
    mod["description"] = source
    ask = Mock(return_value=dict(translation="中文", conflicts=["Alpha", "Beta"], related=["Alpha"]))
    result = library.generate(mod, {}, ask)
    assert [item["name"] for item in result["conflicts"]] == ["Beta"]
    quote = result["conflicts"][0]["evidence"]
    assert quote in source and "Beta" in quote and "BetaExtra" not in quote
    assert result["related"][0]["name"] == "Alpha"


def test_unrelated_substrings_and_steam_links_are_not_names(library, mod):
    mod["description"] = ("Requires HarmonyPlus. Incompatible with LongerMod. "
                          "Details https://steamcommunity.com/sharedfiles/filedetails/?id=987654")
    ask = Mock(return_value=dict(translation="中文", conflicts=["Mod"], related=["Harmony", "files", "steamcommunity.com"]))
    result = library.generate(mod, {}, ask)
    assert not result["conflicts"] and not result["related"]


def test_incomplete_usage_is_not_exact():
    assert briefs._usage({"prompt_tokens": 10}, "abcd", "中文") == {"tokens": 3, "estimated": True}


def test_legacy_partial_converts_crlf_offsets_without_skipping_characters(library, mod):
    first = "First line.\r\nSecond line.\r\n"
    tail = "Remainder."
    mod["description"] = first + tail
    resume = dict(offset=len(first), translations=["前两行"], tags={"conflicts": [], "related": []}, limit=10000)
    library._save("slot", dict(state="partial", revision="old", source="local", source_text=mod["description"],
                                failure_reason="timeout", resume=resume))
    library.attach([mod], {}, migrate=True)
    ask = Mock(return_value=dict(translation="剩余内容", conflicts=[], related=[]))
    result = briefs.BriefLibrary(library.path).generate(mod, {}, ask)
    assert result["state"] == "ready"
    assert result["translation"] == "前两行\n剩余内容"
    ask.assert_called_once_with(tail)


def test_impossible_legacy_checkpoint_cannot_mark_fields_finished(library, mod):
    resume = dict(offset=len(mod["description"]) + 1, translations=["无效进度"], tags={}, limit=0)
    library._save("slot", dict(state="partial", revision="old", source="local", source_text=mod["description"],
                                failure_reason="timeout", resume=resume))
    ask = Mock(return_value=complete())
    result = library.generate(mod, {}, ask)
    assert result["state"] == "ready" and all(result["steps"].values())
    assert result["translation"] == complete()["translation"]
    ask.assert_called_once_with(mod["description"])


def test_identical_workshop_text_reuses_link_checks_without_sharing_physical_reviews(tmp_path, monkeypatch):
    from backend.ai import mod_briefs
    first = dict(path_hash="self", package_id="sample", workshop_id="99881234", name="demo")
    second = dict(first, path_hash="online")
    details = {"99881234": {"description":"Sample-99881234 https://steamcommunity.com/sharedfiles/filedetails/?id=893275674"}}
    calls = []
    extract = mod_briefs.extract_links
    def record(text, wid):
        calls.append(wid)
        return extract(text, wid)
    monkeypatch.setattr(mod_briefs,'extract_links',record)
    library = mod_briefs.BriefLibrary(tmp_path / "briefs.db")
    library.attach([first, second], details)
    assert len(calls) == 1
    assert first["ai_brief"] is not second["ai_brief"]
    assert first['brief_has_links'] and second['brief_has_links']
    details["99881234"]["description"] = "No workshop link"
    library.attach([first], details)
    assert not first['brief_has_links'] and second['brief_has_links']
