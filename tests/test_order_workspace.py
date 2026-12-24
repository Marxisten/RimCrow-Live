from pathlib import Path
import pytest
from backend.managers.order_workspace import inspect_orders,write_draft
from backend.managers.mgr_platform_order import PlatformLoadOrderManager
from tests.test_platform_order import context, ORIGINAL, EDITED


def test_draft_separate_from_platform_and_game(context):
    m=PlatformLoadOrderManager(context)
    m.save_active_mods(EDITED)
    first=inspect_orders(m,'default')
    assert first['game']==ORIGINAL and first['platform']==EDITED
    assert first['revision']=='' and first['draft'] is None
    draft=write_draft(m,'default',dict(ids=ORIGINAL,base=EDITED),'')
    new=inspect_orders(PlatformLoadOrderManager(context),'default')
    assert new['draft']['ids']==ORIGINAL and new['platform']==EDITED
    assert new['revision']==draft['revision']
    with pytest.raises(ValueError):
        write_draft(m,'default',None,'')
    with pytest.raises(ValueError):
        write_draft(m,'other',None,draft['revision'])
    write_draft(m,'default',None,draft['revision'])
    assert inspect_orders(m,'default')==first


def test_bad_xml_not_empty_or_imported(context):
    m=PlatformLoadOrderManager(context)
    m.save_active_mods(EDITED)
    Path(context.mods_config_file).write_text('<x>',encoding='utf8')
    state=inspect_orders(m,'default')
    assert state['game'] is None and state['platform']==EDITED
    assert Path(context.mods_config_file).read_text()=='<x>'
    with pytest.raises(ValueError):
        write_draft(m,'default',dict(ids=[None],base=[]),'')
    assert write_draft(m,'default',dict(ids=[],base=EDITED),'')['draft']['ids']==[]
