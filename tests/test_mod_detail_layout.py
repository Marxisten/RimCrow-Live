from backend.settings import SettingsManager, UIConfig


def test_relation_block_first_on_new_and_existing_default_layouts():
    expected = ["relations_info", "basic_info", "files_info", "time_info", "user_info", "description"]
    assert [b["id"] for b in UIConfig().mod_details_layout] == expected
    old = ["basic_info", "files_info", "time_info", "relations_info", "user_info", "description"]
    blocks = [{"id": key, "visible": key != "time_info"} for key in old]
    manager = object.__new__(SettingsManager)
    ui = manager._parse_config_fragment({"ui": {"mod_details_layout": blocks}})["ui"]
    assert [b["id"] for b in ui["mod_details_layout"]] == expected
    assert not ui["mod_details_layout"][3]["visible"]
    assert [b["id"] for b in blocks] == old

    # Reordering to the original sequence in Settings is still a valid choice.
    saved = {**ui, "mod_details_layout": blocks}
    assert manager._parse_config_fragment({"ui": saved})["ui"]["mod_details_layout"] == blocks
    custom = list(reversed(blocks))
    assert manager._parse_config_fragment({"ui": {"mod_details_layout": custom}})["ui"]["mod_details_layout"] == custom
