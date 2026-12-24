from pathlib import Path
from backend.managers.mod_trash import ModTrash


def test_restore_without_overwrite(tmp_path):
    trash = ModTrash(tmp_path/'trash')
    paths = [tmp_path/f'mod-{i}' for i in range(5)]
    for i, path in enumerate(paths):
        path.mkdir()
        (path/'payload').write_text(str(i))
        trash.put(dict(path=str(path), package_id=f'mod.{i}', name=f'Mod {i}', path_hash=f'id-{i}', store="self"))
    keys = [r['id'] for r in reversed(trash.entries())]
    paths[1].mkdir()
    (paths[1]/'keep').write_text("new")
    items = trash._read()
    items[keys[2]]['expires_at'] = 0
    items[keys[3]]['interrupted'] = True
    trash._write(items)
    assert [r["condition"] for r in reversed(trash.inventory())] == ['ready','occupied','expired','interrupted','ready']
    result = trash.restore_selected(keys + [keys[0], '../fake'])
    assert list(result.values()) == ['restored','occupied','expired','interrupted','restored','invalid']
    assert len(trash.entries()) == 3
    assert (paths[1]/'keep').read_text() == 'new'
    assert (paths[4]/'payload').read_text() == '4'
    assert not paths[3].exists()
