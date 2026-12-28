from types import SimpleNamespace
from unittest.mock import Mock
from backend import api


def test_first_paint_defers_heavy_library_and_refuses_stale_profile(monkeypatch):
    client = api.API.__new__(api.API)
    client.active_context = SimpleNamespace(profile_id="here", is_healthy=True, game_dlc_path="")
    client.sorter = None
    client.load_order_mgr = SimpleNamespace(read_active_mods=lambda: {"active_mods": ["x"]})
    client.is_first_db_init = False
    def fill(rows):
        for row in rows:
            row.update(ai_brief={"state":"ready"}, brief_revision="one")
            row["coexist_workshop_variant"].update(ai_brief={"state":"updated"}, brief_revision="two")
    library = Mock(side_effect=fill)
    monkeypatch.setattr(api.ModDAO, "get_profile_mods", lambda ctx: [
        dict(package_id="x", path_hash="local", name="X", store="local",
             coexist_workshop_variant=dict(package_id="x", path_hash="remote", store="workshop"))])
    monkeypatch.setattr(api.ModDAO, "get_profile_disabled_mods", lambda ctx: [])
    monkeypatch.setattr(api.GroupDAO, "get_groups_structured_by_mod_ids", lambda ids: [])
    monkeypatch.setattr(api, "DLCParser", lambda *a, **k: None)
    monkeypatch.setattr(api, "_attach_mod_library", library)
    monkeypatch.setattr(api, "_attach_mod_titles", lambda rows, _: rows[0].update(title_zh="测试"))
    monkeypatch.setattr(api.version_locks, "annotate", lambda _, rows, *a: rows[0].update(version_lock=dict(missing=False)))
    payload = client._read_mod_list_core_payload(defer_library=True)
    assert payload["library_pending"] and payload["all_mods"][0]["title_zh"] == "测试"
    assert not payload["all_mods"][0]["version_lock"]["missing"]
    assert payload["active_load_order"] == ["x"]
    assert client.get_mod_list_library.__wrapped__(client, "other")["status"] == "error"
    library.assert_not_called()
    rows = client.get_mod_list_library.__wrapped__(client, "here")["data"]
    assert rows == {"local": {"ai_brief": {"state":"ready"}, "brief_revision":"one"},
                    "remote": {"ai_brief": {"state":"updated"}, "brief_revision":"two"}}
    library.assert_called_once()
    full = client._read_mod_list_core_payload()
    assert full["all_mods"][0]["ai_brief"]["state"] == "ready"
    # A cache read failure must leave the retry UI enabled. An empty success
    # would let a bulk AI run reevaluate every existing translation.
    library.side_effect = None
    library.return_value = False
    assert client.get_mod_list_library.__wrapped__(client, "here")["status"] == "error"
