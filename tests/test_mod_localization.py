import json
from pathlib import Path

import pytest

from backend.mod_localization import LocalizationIndex
from backend.ai.language_links import review_links


def write(root, name, text):
    path = Path(root, name)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def language(row, entries, locale="ChineseSimplified", sub="Keyed", folder=""):
    body = "".join(f"<{key}>{text}</{key}>" for key, text in entries.items())
    write(row["path"], f"{folder}Languages/{locale}/{sub}/words.xml", f"<LanguageData>{body}</LanguageData>")


def mod(tmp, key, title=None, pack=False, **more):
    path = tmp / key
    path.mkdir()
    return dict(path=str(path), name=title or key, package_id=key, path_hash=key,
                is_language_pack=pack, **more)


def scan(tmp, items, profile="default", active=()):
    return LocalizationIndex(tmp / 'links.sqlite').inventory(profile, items, '1.7.5041', list(active))


def example(tmp):
    ship = mod(tmp, 'ship.mod', 'Hybrid-Powered Gravships', title_zh='飞船')
    pack = mod(tmp, 'ship.mod.zh', 'Hybrid-Powered Gravships自用汉化', True,
               dependencies_mods=[{'package_id': 'ship.mod'}])
    language(ship, dict(Fuel='Fuel', UpdateNotice_Title='Update v{0}', UpdateNotice_Body='Fuel policy',
                        UpdateNotice_Confirm='Read'), 'English', folder='1.7/')
    language(ship, dict(Unsupported='old'), 'English', folder='1.6/')
    language(ship, dict(UpdateNotice_Title='旧版本'), folder='1.6/')
    language(pack, dict(Fuel='燃料', UpdateNotice_Title='TODO', UpdateNotice_Body='  '))
    return ship, pack


def test_ship_and_pack_only_compare_loaded_nonempty_keys(tmp_path):
    pair = example(tmp_path)
    snap = scan(tmp_path, pair)
    data = snap['assets']['ship.mod']
    assert data['total'] == 4 and data['native'] == 0
    assert data['groups'] == [
        {'packs': [], 'count': 3, 'examples': ['UpdateNotice_Body', 'UpdateNotice_Confirm', 'UpdateNotice_Title']},
        {'packs': ['ship.mod.zh'], 'count': 1, 'examples': ['Fuel']},
    ]
    assert snap['links'][0]['source'] == 'script'
    assert snap['links'][0]['hits'] == 1
    assert 'path' not in snap['assets']['ship.mod'] and str(tmp_path) not in json.dumps(snap)


def test_missing_keys_lazy_lookup_respects_scope_and_rejects_unrelated_packs(tmp_path):
    ship, pack = example(tmp_path)
    db = LocalizationIndex(tmp_path / 'links.sqlite')
    db.inventory('p', [ship, pack], '1.7', [])
    assert db.missing_keys('p', 'ship.mod', ['ship.mod.zh']) == [
        'UpdateNotice_Body', 'UpdateNotice_Confirm', 'UpdateNotice_Title']
    assert 'Fuel' in db.missing_keys('p', 'ship.mod', [])
    with pytest.raises(ValueError):
        db.missing_keys('other', 'ship.mod', [])
    with pytest.raises(ValueError):
        db.missing_keys('p', 'ship.mod', ['wrong'])


def test_defs_scoped_by_type_and_native_chinese(tmp_path):
    target = mod(tmp_path, 'sample')
    write(target['path'], 'Defs/thing.xml', '''<Defs>
      <ThingDef><defName>Thing</defName><label>new building</label><description>这是中文。</description></ThingDef>
      <ThingDef Abstract="True"><defName>Ignore</defName><label>abstract</label></ThingDef>
      <JobDef><defName>Thing</defName><label>another job</label></JobDef>
    </Defs>''')
    language(target, {'Thing.label': '新建筑'}, sub='DefInjected/ThingDef')
    data = scan(tmp_path, [target])['assets']['sample']
    assert data['total'] == 3 and data['native'] == 2
    assert data['groups'][0]['examples'] == ['JobDef/Thing.label']


def test_active_version_conditions_and_no_parent_escape(tmp_path):
    target = mod(tmp_path, 'sample')
    write(target['path'], 'LoadFolders.xml', '''<loadFolders>
       <v1.6><li>old</li></v1.6><v1.7><li>current</li><li IfModActive="x.ext">ext</li>
       <li>../secret</li></v1.7></loadFolders>''')
    for folder in ['old', 'current', 'ext', '../secret']:
        language(target, {folder.strip('./'): 'text'}, 'English', folder=folder+'/')
    assert scan(tmp_path, [target])['assets']['sample']['total'] == 1
    assert scan(tmp_path, [target], active=['X.Ext_steam'])['assets']['sample']['total'] == 2


def test_no_fake_evidence_from_titles_or_dlc_and_exclude_excluded_assets(tmp_path):
    art = mod(tmp_path, 'art', '中文标题', mod_type='Texture')
    assets = [art, mod(tmp_path, 'missing', isMissing=True), mod(tmp_path, 'off', disabled=True),
              mod(tmp_path, 'ludeon.rimworld'), mod(tmp_path, 'rimcrow.companion')]
    assert not scan(tmp_path, assets)['assets']
    base = mod(tmp_path, 'abc', '中文标题', title_zh='中文')
    write(base['path'], 'Languages/English/Keyed/a.xml', '<LanguageData><Bad>')
    assert scan(tmp_path, [base])['assets']['abc']['incomplete']


def test_annotated_chinese_folder_english_alias_and_traditional_only(tmp_path):
    base = mod(tmp_path, 'abc')
    language(base, dict(First='First', Second='Second'), 'English (English)')
    language(base, dict(First='第一'), 'ChineseSimplified (简体中文)')
    language(base, dict(Second='第二'), 'ChineseTraditional (繁體中文)')
    entry = scan(tmp_path, [base])['assets']['abc']
    assert entry['native'] == 1 and entry['total'] == 2


def test_fast_refresh_reuses_terms_but_revisits_changed_versions_and_conditions(tmp_path, monkeypatch):
    from backend import mod_localization
    ship, pack = example(tmp_path)
    write(pack['path'], 'LoadFolders.xml', '<loadFolders><v1.7><li IfModActive="ship.mod">/</li></v1.7></loadFolders>')
    index = LocalizationIndex(tmp_path / 'cached.sqlite')
    def inspect(ids):
        return index.inventory('default', [ship, pack], '1.7', ids, deep=False)
    inspect([])
    reads = []
    read = mod_localization.read_terms
    def record(row, *args):
        reads.append(row["package_id"])
        return read(row, *args)
    monkeypatch.setattr(mod_localization, 'read_terms', record)
    inspect(['b.core'])
    assert not reads
    assert inspect(['ship.mod'])['assets']['ship.mod.zh']['has_zh']
    assert reads == ['ship.mod.zh']
    ship['mod_update_time'] = 100
    inspect(['ship.mod'])
    assert reads == ['ship.mod.zh', 'ship.mod']


def test_manual_override_wins_and_no_cross_variant_link_leak(tmp_path):
    ship, pack = example(tmp_path)
    other = mod(tmp_path, 'other')
    alt = mod(tmp_path, 'online')
    alt['package_id'] = 'ship.mod'
    language(alt, dict(Fuel='fuel', Another='Different'), 'English')
    ship['coexist_workshop_variant'] = alt
    pack['language_pack_owner_result'] = {'owners': [{'package_id': 'other'}]}
    rules = {'ship.mod.zh': {'languagePackOwners': {'owners': ['other'], 'replace': True}}}
    snap = LocalizationIndex(tmp_path / 'links.sqlite').inventory(
        'default', [ship, pack, other], '1.7', [], user_rules=rules)
    assert set(snap['assets']) == {'ship.mod', 'online', 'ship.mod.zh', 'other'}
    assert [(x['owner'], x['source']) for x in snap['links']] == [('other', 'manual')]


def test_minor_key_overlap_without_declared_ownership_needs_review(tmp_path):
    base = mod(tmp_path, 'test.large')
    pack = mod(tmp_path, 'other.suite', pack=True)
    language(base, {'Text'+str(i): 'Details' for i in range(150)}, 'English')
    language(pack, {'Text'+str(i): '内容' for i in range(140, 240)})
    snap = scan(tmp_path, [base, pack])
    assert [link['source'] for link in snap['links']] == ['candidate']


@pytest.mark.parametrize("total,shared,pack_total,hint", [
    (578, 206, 825, False),  # related forks with many reused Def names
    (323, 19, 34, False),    # small language pack partly included in a larger unrelated mod
    (3360, 2, 715, True),    # an extension loads after its framework
])
def test_only_partial_shared_fields_do_not_pin_an_unrelated_pack(tmp_path, total, shared, pack_total, hint):
    base = mod(tmp_path, 'base.fork', title='Base Fork')
    pack = mod(tmp_path, 'other.zh', title='Another mod 中文', pack=True,
               language_pack_owner_result={'owners': [{'package_id': 'base.fork'}]} if hint else {})
    language(base, {'Field'+str(i): 'English' for i in range(total)}, 'English')
    language(pack, {'Field'+str(i): '中文' for i in range(total-shared, total-shared+pack_total)})
    index = LocalizationIndex(tmp_path / 'links.sqlite')
    snap = index.inventory('default', [base, pack], '1.7', [])
    link, = snap['links']
    assert link['hits'] == shared and link['source'] == 'candidate'
    assert len(index.missing_keys('default', 'base.fork', ['other.zh'])) == total
    index.review('default', [link['id']], False, lambda todo: ({key: 'yes' for key in todo}, {}))
    assert len(index.missing_keys('default', 'base.fork', ['other.zh'])) == total-shared


def test_a_collection_can_cover_a_whole_small_extension_without_a_name_hint(tmp_path):
    base = mod(tmp_path, 'series.small')
    pack = mod(tmp_path, 'collection.zh', pack=True)
    language(base, {'Menu'+str(i): 'English' for i in range(16)}, 'English')
    language(pack, {'Menu'+str(i): '中文' for i in range(800)})
    snap = scan(tmp_path, [base, pack])
    assert snap['links'][0]['source'] == 'script'


def ambiguous(tmp):
    base = mod(tmp, 'alice.base', 'Twenty Wolves')
    pack = mod(tmp, 'other.chinese', 'Twenty Wolves 中文汉化', True)
    language(base, dict(PackText='Wolf'), 'English')
    language(pack, dict(OldId='旧词'))
    return base, pack


def test_ai_pins_cannot_be_fabricated_leaked_or_silently_replaced(tmp_path):
    pair = ambiguous(tmp_path)
    index = LocalizationIndex(tmp_path / 'links.sqlite')
    snap = index.inventory('p', pair, '1.7', [])
    link = snap['links'][0]
    assert link['source'] == 'candidate' and link['decision'] is None
    calls = []

    def reply(payload, _):
        calls.append(json.loads(payload))
        assert str(tmp_path) not in payload
        return {'results': [{'id': 0, 'decision': 'yes'}], '_usage': {'tokens': 7}}

    def review(fn=reply, force=False):
        return review_links(index, 'p', [link['id']], force, fn)

    assert review()['usage']['tokens'] == 7
    assert review()['decisions'] == {link['id']: 'yes'}
    assert len(calls) == 1
    for invalid in [[], [{'id': 7, 'decision': 'no'}], [{'id': 0, 'decision': 'maybe'}],
                    [{'id': 0, 'decision': 'no'}] * 2]:
        with pytest.raises(ValueError):
            review(lambda *_: {'results': invalid}, True)
    with pytest.raises(ValueError):
        review_links(index, 'q', [link['id']], True, reply)
    with pytest.raises(ValueError):
        review_links(index, 'p', ['bogus'], True, reply)
    assert scan(tmp_path, pair, 'p')['links'][0]['decision'] == 'yes'
    assert scan(tmp_path, pair, 'q')['links'][0]['decision'] is None
    review(lambda *_: {'results': [{'id': 0, 'decision': 'no'}]}, True)
    assert scan(tmp_path, pair, 'p')['links'][0]['decision'] == 'no'
    language(pair[1], dict(PackText='狼群', OtherId='内容'))
    refreshed = scan(tmp_path, pair, 'p')['links'][0]
    assert refreshed['decision'] is None and refreshed['id'] != link['id']


def test_overlapping_and_composite_packs_are_grouped_not_double_counted(tmp_path):
    base, first = example(tmp_path)
    second = mod(tmp_path, 'addon.zh', pack=True, dependencies_mods=[{'package_id': 'ship.mod'}])
    language(second, dict(Fuel='燃料', UpdateNotice_Title='提醒'))
    snap = scan(tmp_path, [base, first, second])
    groups = snap['assets']['ship.mod']['groups']
    assert sum(g['count'] for g in groups if g['packs']) == 2
    assert [g['packs'] for g in groups if 'Fuel' in g['examples']] == [['addon.zh', 'ship.mod.zh']]


def test_fast_inventory_reuses_assembly_but_rechecks_rules_versions_and_deep_scans(tmp_path, monkeypatch):
    from backend import mod_localization
    ship, pack = example(tmp_path)
    index = LocalizationIndex(tmp_path / 'fast.sqlite')
    rows = [ship, pack]
    builds = []
    assemble = mod_localization._assemble
    def record(*args):
        builds.append(args[0])
        return assemble(*args)
    monkeypatch.setattr(mod_localization, '_assemble', record)
    def inspect(**options):
        return index.inventory('default', rows, '1.7', [], **options)
    original = inspect(deep=False)
    assert inspect(deep=False) == original
    assert builds == ['default']
    pack['language_pack_owner_result'] = {'owners': [{'package_id':'extra'}]}
    inspect(deep=False)
    assert len(builds) == 2
    inspect(deep=False, user_rules={'ship.mod.zh':{'languagePackOwners':{'replace':True}}})
    assert len(builds) == 3
    ship['local_version_id'] = 'second'
    inspect(deep=False)
    inspect(deep=True)
    assert len(builds) == 5
    assert inspect(deep=False)['assets']
    assert len(builds) == 5
    index.inventory('other', rows, '1.7', [], deep=False)
    assert builds[-1] == 'other'
