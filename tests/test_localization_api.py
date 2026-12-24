from types import SimpleNamespace
from unittest.mock import Mock


def test_local_checks_never_call_provider_and_review_uses_profile(tmp_path, monkeypatch):
    from backend import api
    from backend.ai import mod_briefs

    client = api.API.__new__(api.API)
    client.active_context = SimpleNamespace(profile_id="here", is_healthy=True, game_version="1.7")
    client.sorter = None
    client.ai_mgr = object()
    client._ai_check_enable_with_config = Mock(return_value={"status": "success"})
    monkeypatch.setattr(api, 'DATA_DIR', tmp_path)
    pair = []
    for key, name, lang, kind in [('author.test', 'Shuttles', 'English', 'Assembly'),
                                  ('translator.zh', 'Shuttles 汉化', 'ChineseSimplified', 'LanguagePack')]:
        folder = tmp_path / key
        words = folder / 'Languages' / lang / 'Keyed'
        words.mkdir(parents=True)
        words.joinpath('a.xml').write_text('<LanguageData><Ship>Ship</Ship></LanguageData>' if lang == 'English'
                                           else '<LanguageData><Old>飞船</Old></LanguageData>', encoding='utf-8')
        pair.append(dict(path_hash=key, package_id=key, mod_type=kind, name=name, path=str(folder)))
    monkeypatch.setattr(api.ModDAO, 'get_profile_mods', lambda ctx: pair)
    request = Mock(return_value={'results': [{'id': 0, 'decision': 'yes'}]})
    monkeypatch.setattr(mod_briefs, 'request_json', request)
    assert client.mod_localization_inventory('other', [])['status'] == 'error'
    assert client.mod_localization_inventory('here', [42])['status'] == 'error'
    data = client.mod_localization_inventory('here', ['author.test'])['data']
    assert len(data['links']) == 1
    keys = [data['links'][0]['id']]
    assert not client._ai_check_enable_with_config.called
    assert client.mod_localization_review('other', keys, True)['status'] == 'error'
    assert client.mod_localization_review('here', ['fake'], True)['status'] == 'error'
    assert not request.called
    assert client.mod_localization_review('here', keys, False)['status'] == 'success'
    assert request.call_count == 1
    assert request.call_args.args[0] is client.ai_mgr
    assert client.mod_localization_review('here', keys, False)['status'] == 'success'
    assert request.call_count == 1
    request.side_effect = TimeoutError()
    assert client.mod_localization_review('here', keys, True)['data']['failure_reason'] == 'timeout'
    assert client.mod_localization_inventory('here', [])['data']['links'][0]['decision'] == 'yes'
    client.sorter = SimpleNamespace(rule_mgr=SimpleNamespace(user_mod_rules={
        'translator.zh': {'languagePackOwners': {'replace': True, 'owners': ['author.test']}}
    }))
    monkeypatch.setattr(api, '_attach_effective_rules_to_mod_instances', lambda rows, rules: None)
    explicit = client.mod_localization_inventory('here', [])['data']['links'][0]
    assert explicit['source'] == 'manual'
    assert client.mod_localization_review('here', [explicit['id']], True)['status'] == 'error'
    assert request.call_count == 2
