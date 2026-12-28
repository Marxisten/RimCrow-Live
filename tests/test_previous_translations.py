"""A visible previous translation must never count as a successful new translation."""
from unittest.mock import Mock

import pytest

from backend.ai.mod_briefs import BriefLibrary, brief_task
from backend.translation.mod_titles import ModTitleCache


def asset(**kw):
    return dict(dict(path_hash="a", name="One", package_id="test.one", workshop_id="123456",
                     store="workshop", description="Requires Harmony."), **kw)


def good(text):
    return dict(translation=text, conflicts=[], related=["Harmony"])


def test_updated_steam_keeps_only_the_last_good_text_until_refresh_succeeds(tmp_path):
    cache = BriefLibrary(tmp_path / "briefs.sqlite")
    item = asset()
    cache.generate(item, dict(description="Requires Harmony."), lambda text: good("需要前置。"))
    new = dict(description="Adds a shiny drill.")
    cache.attach([item], {"123456": new})
    state = item["ai_brief"]
    assert state["state"] == "updated" and state["previous_translation"] == "需要前置。"
    assert state["source_text"] == new["description"] and state["source"] == "steam"
    assert not any(key in state for key in ("translation", "related", "conflicts", "links", "resume"))
    assert not any(state["steps"].values()) and item["brief_mode"] == "translate"
    assert brief_task(item, new, state)["mode"] == "translate"
    # Even a complete set of relationship results does not complete a missing translation.
    failed = cache.generate(item, new, Mock(return_value={"conflicts": [], "related": []}))
    assert failed["state"] == "partial" and failed["previous_translation"] == "需要前置。"
    assert not failed["steps"]["translation"]
    restarted = BriefLibrary(cache.path)
    assert restarted.status(item, {})["previous_translation"] == "需要前置。"
    ask = Mock(return_value={"translation": "增加一个新钻头。"})
    result = restarted.generate(item, new, ask)
    ask.assert_called_once_with(new["description"], fields=["translation"])
    assert result["state"] == "ready" and result["translation"] == "增加一个新钻头。"
    assert "previous_translation" not in result
    assert "previous_translation" not in restarted.status(item, new)
    assert restarted.generate(item, {}, ask)["translation"] == result["translation"]
    assert ask.call_count == 1


def test_updates_across_errors_empty_text_and_local_snapshots(tmp_path):
    cache = BriefLibrary(tmp_path / "briefs.sqlite")
    item = asset(workshop_id="", local_version_id="snap-a", store="local")
    cache.generate(item, {}, lambda text: good("第一版。"))
    item.update(local_version_id="snap-b", description="Added a new feature.")
    cache.generate(item, {}, Mock(side_effect=TimeoutError()))
    item.update(description="Rewrote the feature.")
    state = cache.generate(item, {}, Mock(return_value=good("English only")))
    assert state["previous_translation"] == "第一版。" and state["state"] == "partial"
    item.update(description="")
    assert cache.generate(item, {}, None)["previous_translation"] == "第一版。"
    item.update(description="新版有新功能。")
    current = cache.generate(item, {}, lambda *args, **kw: good("不应替换原文。"))
    assert current["translation"] == item["description"] and not current.get("previous_translation")
    item.update(description="Requires Harmony.", local_version_id="snap-a")
    assert cache.status(item, {})["translation"] == "第一版。"


@pytest.mark.parametrize("different", [dict(package_id="other.mod"), dict(workshop_id="654321")])
def test_reused_folder_does_not_expose_another_mod_or_its_relationships(tmp_path, different):
    cache = BriefLibrary(tmp_path / "briefs.sqlite")
    cache.generate(asset(), {}, lambda text: good("原有译文"))
    for description in ("Requires Harmony.", "Other content."):
        state = cache.status(asset(description=description, **different), {})
        assert state["state"] == "new"
        assert not any(state.get(key) for key in ("translation", "previous_translation", "related"))


def test_title_origin_identifies_a_rename_and_isolates_forks_and_failures(tmp_path):
    cache = ModTitleCache(tmp_path / "titles.sqlite")
    cache.translate([asset()], lambda req: {"t0": "一号"})
    other = asset(workshop_id="654321", name="Fork", path_hash="other")
    cache.attach([other])
    assert not other.get("previous_title_zh")
    cache.translate([other], lambda req: {"t0": "分支"})
    item = asset(name="One v2", path_hash="moved")
    cache = ModTitleCache(cache.path)
    cache.attach([item])
    assert not item["title_zh"] and item["previous_title_zh"] == "一号"
    cache.translate([item], lambda req: {"t0": "invalid"})
    assert not item["title_zh"] and item["previous_title_zh"] == "一号"
    cache.translate([item], lambda req: {"t0": "一号新版"})
    assert item["title_zh"] == "一号新版" and not item.get("previous_title_zh")
    original = asset()
    cache.attach([original, other])
    assert original["title_zh"] == "一号" and other["title_zh"] == "分支"


def test_only_unambiguous_legacy_name_can_be_shown_as_previous(tmp_path):
    cache = ModTitleCache(tmp_path / "titles.sqlite")
    cache.save([("test.one", "One", "一号")])
    item = asset(name="One 2")
    cache.attach([item])
    assert item["previous_title_zh"] == "一号" and not item["title_zh"]
    fork = asset(name="Three", path_hash="x", workshop_id="654321")
    item["coexist_workshop_variant"] = fork
    cache.attach([item])
    assert not item.get("previous_title_zh") and not fork.get("previous_title_zh")
    cache.save([("test.one", "Fork", "分支")])
    cache.attach([fork])
    assert not fork.get("previous_title_zh")
    chinese = asset(name="新中文名")
    cache.attach([chinese])
    assert not chinese.get("previous_title_zh")
