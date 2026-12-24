from backend.ai.log_patch_evidence import find_category_patch


PATCH = """<Patch><Operation Class="PatchOperationAdd">
    <xpath>Defs/ThingDef[defName="TestGate"]</xpath>
    <value><designationCategory>Doors</designationCategory></value>
</Operation></Patch>"""
CANDIDATE = {"def_name": "TestGate", "category": "Doors", "parent": "GateBase"}
OWNER = {"package_id": "some.owner"}


def setup_patch(tmp_path, path="Compat pack", patch=PATCH):
    mod = tmp_path / "Sorter"
    folder = mod / "Compat pack" / "Patches"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "doors.xml").write_text(patch)
    (mod / "LoadFolders.xml").write_text(
        f'<loadFolders><v1.6><li IfModActive="Some.Owner">{path}</li></v1.6></loadFolders>')
    return {"version": "1.7"}, [OWNER, {
        "package_id": "other.sorter", "name": "Sorter", "position": 12, "path": mod,
    }]


def test_direct_category_evidence_falls_back_to_nearest_compatible_version(tmp_path):
    snapshot = setup_patch(tmp_path)
    match = find_category_patch(snapshot, CANDIDATE, OWNER)
    assert match["package_id"] == "other.sorter"
    assert match["position"] == 12
    assert match["operation"] == "PatchOperationAdd"
    assert "doors.xml" in match["evidence"] and str(tmp_path) not in str(match)
    assert not find_category_patch(snapshot, dict(CANDIDATE, category="Walls"), OWNER)
    assert not find_category_patch(snapshot, dict(CANDIDATE, def_name="Test"), OWNER)
    assert not find_category_patch(snapshot, CANDIDATE, {"package_id": "another.owner"})


def test_category_evidence_rejects_unsafe_paths_and_inactive_patches(tmp_path):
    assert not find_category_patch(setup_patch(tmp_path, "../Sorter/Compat pack"), CANDIDATE, OWNER)
    assert not find_category_patch(setup_patch(tmp_path, patch="<Patch>"), CANDIDATE, OWNER)
    snapshot = setup_patch(tmp_path)
    (tmp_path / "Sorter" / "LoadFolders.xml").write_text(
        '<loadFolders><v1.6><li IfModActive="Some.Owner">Compat pack</li></v1.6>'
        '<v1.7><li IfModActive="Some.Other">Compat pack</li></v1.7></loadFolders>')
    assert not find_category_patch(snapshot, CANDIDATE, OWNER)
