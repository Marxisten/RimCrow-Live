from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from xml.etree import ElementTree

import pytest
from backend.managers.residue_review import annotate, archive, saved_tokens


@pytest.fixture
def review(tmp_path):
    mods, config, backup = (tmp_path / name for name in ("Mods", "Config", "backup"))
    mods.mkdir()
    config.mkdir()
    mod = mods / "old"
    (mod / "Textures").mkdir(parents=True)
    (mod / "Textures" / "empty").mkdir()
    (mod / "Textures" / "demo.dds").write_bytes(b"demo")
    ctx = SimpleNamespace(game_config_path=str(config), game_dlc_path=str(tmp_path / "DLC"), backup_dir=backup)
    hidden = config / "Mod_unknown.xml"
    hidden.write_text("hidden")
    shared = config / "Mod_shared.xml"
    shared.write_text("keep")
    refs = {"pkg:shared": {"other"}}

    def preview():
        groups = []
        for path in (mod, hidden, shared):
            if not path.exists():
                continue
            item = {"id": path.name, "path": str(path), "name": path.name,
                    "type": "directory" if path == mod else "settings_file", "confidence":"high"}
            pid = {mod: "old", shared:"shared"}.get(path)
            groups.append({"package_id":pid, "items":[item]})
        return annotate({"groups":groups, "scan_roots":[str(mods)], "summary":{}}, ctx, refs, [])

    return preview, ctx, mod, hidden, shared, refs


def test_residue_backup_has_exact_contents_and_unknown_items_are_separate(review):
    preview, ctx, mod, hidden, shared, _ = review
    info = preview()
    assert info["summary"] == {"residue":1,"reusable":1,"unknown":1}
    removable, unknown, protected = [g["items"][0] for g in info["groups"]]
    assert unknown["category"] == "unknown"
    assert protected["protected"] and protected["referenced_by"] == ["other"]
    for row in (protected, {"id":"bad"}, dict(unknown, category="residue")):
        with pytest.raises(ValueError):
            archive(preview, ctx.backup_dir, [row], lambda: False)
    result = archive(preview, ctx.backup_dir, [removable], lambda: False)
    assert result["removed"] == [str(mod)] and not result["failed"]
    folder = Path(result["backup"])
    assert (folder/"0/old/Textures/demo.dds").read_bytes() == b"demo"
    assert (folder/"0/old/Textures/empty").is_dir() and (folder/"manifest.json").exists()
    assert not mod.exists() and hidden.exists() and shared.exists()


def test_races_and_failed_backup_preserve_source(review):
    preview, ctx, mod, hidden, shared, refs = review
    item = preview()["groups"][0]["items"][0]
    with pytest.raises(ValueError):
        archive(preview,ctx.backup_dir,[item],lambda: True)
    with patch("backend.managers.residue_review.shutil.copy2",side_effect=OSError("disk full")), pytest.raises(OSError):
        archive(preview,ctx.backup_dir,[item],lambda: False)
    refs["pkg:old"] = {"current"}
    with pytest.raises(ValueError):
        archive(preview,ctx.backup_dir,[item],lambda: False)
    refs.clear()
    (mod/"Textures"/"demo.dds").write_bytes(b"changed")
    with pytest.raises(ValueError):
        archive(preview,ctx.backup_dir,[item],lambda: False)
    (mod/"About.xml").write_text("new install")
    assert preview()["groups"][0]["items"][0]["protected"]
    assert (mod/"Textures"/"demo.dds").read_bytes() == b"changed"
    assert hidden.exists() and shared.exists()


def test_other_profile_inspection_does_not_create_files(review):
    _, ctx, *_ = review
    assert saved_tokens(ctx) == [] and not ctx.backup_dir.exists()
    ctx.backup_dir.mkdir()
    path = ctx.backup_dir / "RimCrow_Active.rml"
    path.write_text("<savedModList><meta><modIds><li>foo_steam</li></modIds></meta></savedModList>")
    assert saved_tokens(ctx) == ["foo_steam"]
    path.write_text("broken")
    with pytest.raises(ElementTree.ParseError):
        saved_tokens(ctx)
