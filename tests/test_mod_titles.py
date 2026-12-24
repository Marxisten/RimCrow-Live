from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from backend.translation.mod_titles import ModTitleCache


def mod(pid="test.icon", name="Icons", path_hash="a"):
    return dict(package_id=pid, name=name, path_hash=path_hash)


def test_titles_are_independent_of_briefs_aliases_and_install_location(tmp_path):
    path = tmp_path / "titles.sqlite"
    titles = ModTitleCache(path)
    first = dict(mod(), alias_name="自定义", ai_brief={"state": "ready", "translation": "中文简介"})
    titles.attach([first])
    assert not path.exists()
    saved = titles.save([("Test.ICON", "Icons", "图标"), ("test.icon", "Icons Plus", "图标增强")])
    assert saved == 2
    variant = mod(name="Icons Plus", path_hash="b")
    first["coexist_workshop_variant"] = variant
    second = mod(path_hash="new-path")
    other = mod(pid="unrelated.icon")
    renamed = mod(name="Icons 2")
    ModTitleCache(path).attach([first, second, other, renamed])
    assert first["title_zh"] == second["title_zh"] == "图标"
    assert variant["title_zh"] == "图标增强"
    assert not other["title_zh"] and not renamed["title_zh"]
    assert first["alias_name"] == "自定义" and first["name"] == "Icons"
    assert first["ai_brief"] == {"state": "ready", "translation": "中文简介"}


def test_batch_keys_ignore_order_and_keep_only_valid_translations(tmp_path):
    cache = ModTitleCache(tmp_path / "titles.sqlite")
    items = [mod(), mod(name="Tools", path_hash="b"), mod(name="Other", path_hash="c"),
             mod(name="Icons", path_hash="d"), mod(name="中文", path_hash="e")]
    service = Mock(return_value={"t1": "工具", "t0": "图标", "t2": "Other", "t3": "额外"})
    cache.translate(items, service)
    assert service.call_args.args[0] == {"t0": "Icons", "t1": "Tools", "t2": "Other"}
    assert [x["title_zh"] for x in items] == ["图标", "工具", "", "图标", ""]
    cached = [mod(), mod(name="Tools"), mod(name="中文")]
    cache.translate(cached, service)
    assert service.call_count == 1
    assert [x["title_zh"] for x in cached] == ["图标", "工具", ""]


def test_invalid_results_and_failures_never_replace_cached_names(tmp_path):
    cache = ModTitleCache(tmp_path / "titles.sqlite")
    cache.save([("test.icon", "Icons", "图标")])
    for bad in ("", "Plain English", "图标\n额外说明", "<b>图标</b>", "文"*200, None):
        assert cache.save([("test.icon", "Icons", bad)]) == 0
    with pytest.raises(RuntimeError):
        cache.translate([mod(name="New")], Mock(side_effect=RuntimeError("offline")))
    item = mod()
    cache.attach([item])
    assert item["title_zh"] == "图标"


def test_title_api_limits_scope_and_translates_names_only(tmp_path, monkeypatch):
    from backend import api
    monkeypatch.setattr(api, "DATA_DIR", tmp_path)
    obj = object.__new__(api.API)
    obj.active_context = SimpleNamespace(profile_id="one")
    obj._library_assets = Mock(return_value=[dict(mod(), description="Private", alias_name="别名")])
    obj.translation_translate_document = Mock(return_value={"status": "success", "data": {
        "segments": [{"key": "t0", "text": "图标"}]}})
    request = [{"path_hash": "a", "name": "Icons"}]
    assert obj.mod_title_translate(request, "wrong")["status"] == "error"
    assert obj.mod_title_translate(request * 33, "one")["status"] == "error"
    assert obj.mod_title_translate([{"path_hash": "a", "name": "stale"}], "one")["data"] == []
    obj.translation_translate_document.assert_not_called()
    for _ in range(2):
        result = obj.mod_title_translate(request, "one")
        assert result["data"] == [{"path_hash": "a", "name": "Icons", "title_zh": "图标"}]
    assert obj.translation_translate_document.call_count == 1
    document, language = obj.translation_translate_document.call_args.args
    assert language == "zh-CN"
    assert document["segments"] == [{"key": "t0", "role": "title", "text": "Icons"}]

def test_title_display_is_per_profile_and_does_not_require_a_translation(tmp_path):
    db = tmp_path / "titles.sqlite"
    titles = ModTitleCache(db)
    assert not titles.display("new")
    assert titles.display("first", True)
    assert ModTitleCache(db).display("first")
    assert not titles.display("second")
    item = mod()
    titles.attach([item])
    assert not item["title_zh"]
    assert not titles.display("first", False)
