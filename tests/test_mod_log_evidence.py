"""No application startup, model access or real user data in log evidence tests."""

import json

import pytest

from backend.ai import mod_log_evidence as evidence


MODS = [
    {"package_id": "Author.One.Extended", "name": "One Extended", "workshop_id": "1122334455"},
    {"package_id": "Author.One", "name": "One", "path": r"D:\My Mods\One Files"},
    {"package_id": "Example.Two", "name": "Two Mods"},
    {"package_id": "brrainz.harmony", "name": "Harmony"},
]


def analyze(tmp_path, lines, mods=MODS, filename="Player.log", encoding="utf-8"):
    path = tmp_path / filename
    path.write_text("\n".join(lines), encoding=encoding)
    before = path.read_bytes()
    result = evidence.analyze_game_log(path, mods)
    assert path.read_bytes() == before
    return result


def test_player_uses_exact_package_ids_and_physical_lines(tmp_path):
    result = analyze(tmp_path, [
        "RimWorld 1.7.4567 rev123",
        "",
        "Loaded [Author.One] without errors",
        "[AUTHOR.ONE.Extended_steam] incompatible with Example.Two.",
        "Error loading [Author.One.extended.addon]",
        "Config error in [author.one_local]: Foo",
        "[AUTHOR.ONE.Extended_steam] incompatible with Example.Two.",
    ], filename="Player-prev.log", encoding="utf-8-sig")
    assert result["version"] == "1.7.4567"
    assert result["scanned"] == 7 and not result["truncated"]
    conflict, unknown, exact = result["rows"]
    assert conflict["kind"] == "conflict" and conflict["count"] == 2
    assert conflict["pids"] == ["author.one.extended", "example.two"]
    assert conflict["match"] == "explicit" and conflict["line"] == 4
    assert unknown["pids"] == [] and unknown["match"] == "unresolved"
    assert exact["pids"] == ["author.one"] and exact["line"] == 6


@pytest.mark.parametrize("filename", ["RimCrow_Realtime.log", "RimCrow_Realtime-prev.log"])
def test_companion_preserves_context_and_counts_across_broken_records(tmp_path, filename):
    record = {
        "level": "ERROR", "message": "Target unavailable",
        "context": {"inferredType": "PatchWarning", "relatedModIds": ["AUTHOR.One.Extended", "unknown.pkg"],
                    "relatedFiles": [r"D:\My Mods\One Files\Patches\bad.xml"]},
    }
    result = analyze(tmp_path, [
        json.dumps({"level": "INFO", "message": "Testing exception handler", "gameVersion": "1.6.4567"}),
        "{incomplete",
        json.dumps(record),
        json.dumps({"level": "WARNING", "message": "Welcome", "context": {"relatedModIds": ["Example.Two"]}}),
        json.dumps({**record, "count": 3}),
        json.dumps({"level": "ERROR", "message": "未知错误", "context": None}),
    ], filename=filename)
    assert result["version"] == "1.6.4567" and result["scanned"] == 6
    patch, other = result["rows"]
    assert patch["kind"] == "patch" and patch["count"] == 4 and patch["line"] == 3
    assert set(patch["pids"]) == {"author.one.extended", "author.one"}
    assert patch["match"] == "explicit"
    assert other["message"] == "未知错误" and other["kind"] == "other"
    assert other["match"] == "unresolved"


def test_duplicate_refs_never_inherit_an_owner_or_become_an_extra_exception(tmp_path):
    result = analyze(tmp_path, [
        "Exception in OnGUI: System.NullReferenceException: Error",
        "[Ref 1234ABCD] Duplicate stacktrace, see ref for original",
        "   at HarmonyLib.PatchProcessor.Patch ()",
        "   - PREFIX Example.Two: Void Mod.Prefix()",
        "Ordinary message",
        "Exception in OnGUI: System.NullReferenceException: Error",
        "[Ref 1234ABCD] Duplicate stacktrace, see ref for original",
        "Ordinary message",
        "[Ref CDEF5678] Duplicate stacktrace, see ref for original",
        "[Ref CDEF5678] Duplicate stacktrace, see ref for original",
    ])
    exception, duplicate = result["rows"]
    assert exception["kind"] == "exception" and exception["line"] == 1
    assert "1234ABCD" in exception.get("detail", "") + exception["message"]
    assert duplicate["kind"] == "reference" and duplicate["line"] == 9
    for row in result["rows"]:
        assert row["count"] == 2 and row["pids"] == [] and row["match"] == "unresolved"


def test_only_unambiguous_explicit_paths_names_and_workshop_references(tmp_path):
    mods = MODS + [{"package_id": "copy.mod", "name": "Two Mods"}]
    rows = analyze(tmp_path, [
        r"XML error: D:\My Mods\One Files\Defs\file.xml",
        "Patch operation failed",
        r"File: D:\steamapps\workshop\content\294100\1122334455\Patches\bad.xml",
        "Missing dependency for [One Extended]",
        "Error loading [Two Mods]",
        "Error loading [One Extended Translation]",
        "Could not resolve cross-reference to TestDef named 1122334455",
        "Failed to load Workshop ID: 1122334455",
    ], mods)["rows"]
    assert [r["pids"] for r in rows] == [
        ["author.one"], ["author.one.extended"], ["author.one.extended"],
        [], [], [], ["author.one.extended"],
    ]
    assert [r["kind"] for r in rows[1:3]] == ["patch", "missing"]
    assert rows[5]["kind"] == "reference"


def test_dll_and_stack_require_one_installed_owner_without_loading_code(tmp_path):
    mods = []
    for pid, assemblies in [
        ("Some.Mod", ["MyLib.Main", "Shared", "0Harmony"]),
        ("Other.Mod", ["OtherLib", "Shared"]),
    ]:
        path = tmp_path / pid
        mods.append({"package_id": pid, "path": str(path)})
        directory = path / "1.7" / "Assemblies"
        directory.mkdir(parents=True)
        for assembly in assemblies:
            (directory / (assembly + ".dll")).write_bytes(b"not executable")
    rows = analyze(tmp_path, [
        "Exception ticking Pawn_123: System.NullReferenceException",
        "   at MyLib.Main.Component.Tick ()",
        "   at OtherLib.Update ()",
        "   - POSTFIX Other.Mod: Void OtherLib.Postfix()",
        "Exception ticking Pawn_456: System.NullReferenceException",
        "   at MyLib.Main.Component.Tick ()",
        "Exception in menu",
        "   at Shared.Data.Run ()",
        "Exception in draw",
        "   at HarmonyLib.PatchProcessor.Patch ()",
        "   at (wrapper dynamic-method) OtherLib.Code:Update_Patch1()",
        "   - PREFIX Some.Mod: Void MyLib.Main.Prefix ()",
        "Error loading assembly OtherLib.dll",
        "Error loading assembly Shared.dll",
    ], mods)["rows"]
    stack, ambiguous, wrappers, explicit, shared = rows
    assert stack["pids"] == ["some.mod"] and stack["match"] == "stack"
    assert stack["count"] == 2 and "MyLib.Main.Component.Tick" in stack["detail"]
    assert explicit["match"] == "explicit" and explicit["pids"] == ["other.mod"]
    assert all(row["match"] == "unresolved" for row in [ambiguous, wrappers, shared])


def test_sanitize_and_limit_excerpts(tmp_path):
    rows = analyze(tmp_path, [
        "Error loading [Example.Two] from C:\\Users\\PrivateName\\Docs\x00 password='hush hush' "
        "Authorization: Bearer token-value https://private.example/?api_key=demo-value " + "x" * 3000,
        "Exception in OnGUI",
        r"  at SomeClass.OnGUI () in C:\Users\PrivateName\file.cs: token=demo-value",
    ])["rows"]
    output = json.dumps(rows, ensure_ascii=False)
    for secret in ["PrivateName", "hush", "token-value", "demo-value", "private.example", "\\u0000"]:
        assert secret not in output
    assert len(rows[0]["message"]) <= 360 and len(rows[1].get("detail", "")) <= 300


def test_limits_and_broken_input_preserve_valid_events(tmp_path, monkeypatch):
    path = tmp_path / "Player.log"
    path.write_bytes(b"\xff\x81\nError in [example.two]\n" + b"x" * 1024 + b"\nException: later\n")
    monkeypatch.setattr(evidence, "_MAX_BYTES", 512)
    result = evidence.analyze_game_log(str(path), MODS)
    assert result["truncated"]
    assert result["rows"][0]["line"] == 2
    assert result["rows"][0]["pids"] == ["example.two"]
    assert analyze(tmp_path, ["XML error: [One Extended]"], encoding="utf-16")["rows"][0]["pids"] == ["author.one.extended"]


def test_bounded_distinct_rows_retain_repeats(tmp_path, monkeypatch):
    monkeypatch.setattr(evidence, "_MAX_ROWS", 2)
    result = analyze(tmp_path, [
        "Config error in [Example.Two]: item A",
        "Config error in [Example.Two]: item B",
        "Config error in [Example.Two]: item C",
        "Config error in [Example.Two]: item A",
    ])
    assert len(result["rows"]) == 2 and result["truncated"]
    assert result["rows"][0]["count"] == 2


def test_waylith_severity_and_inner_exceptions_belong_to_one_event(tmp_path):
    lines = [
        "2026-12-19 14:00:00.001  INFO [Verse] RimWorld 1.7.5041 rev21",
        "2026-12-19 14:00:00.002  INFO [Verse] Crash reporting enabled",
        "2026-12-19 14:00:00.003  INFO [Verse] Patch report [One]: 0 failed",
        "2026-12-19 14:00:00.004 ERROR [Verse] Error in static constructor of [Example.Two]: TypeInitializationException",
        "  ---> HarmonyLib.HarmonyException: Patching exception in method",
        "  ---> System.InvalidOperationException: value not found",
        "[Ref ABCDEF12]",
        "   at TestMod.Code.Work ()",
        "   --- End of inner exception stack trace ---",
        "[Ref ABCDEF13]",
        "   at HarmonyLib.PatchProcessor.Patch ()",
        "2026-12-19 14:00:00.005 ERROR [Verse] 载入组件时出错",
        "2026-12-19 14:00:00.006 ERROR [Verse] 载入组件时出错",
        '2026-12-19 14:00:00.007  WARN [Verse] Potential mod conflict: mod "One Extended" patched a method',
    ]
    result = analyze(tmp_path, lines)
    assert result["version"] == "1.7.5041"
    patch, error, conflict = result["rows"]
    assert patch["kind"] == "patch" and patch["line"] == 4 and patch["pids"] == ["example.two"]
    assert error["message"] == "载入组件时出错" and error["count"] == 2 and error["line"] == 12
    assert conflict["kind"] == "conflict" and conflict["pids"] == ["author.one.extended"]


def test_metadata_dependencies_and_harmony_patches_are_not_error_owners(tmp_path):
    line = ("XML error: <tag>bad</tag> doesn't correspond to any field in type ModDependency. "
            "Context: <li><packageId>brrainz.harmony</packageId><displayName>Harmony</displayName></li>")
    rows = analyze(tmp_path, [
        line,
        "  at Verse.Log.Error ()",
        "  - POSTFIX brrainz.harmony: Void HarmonyLib.Process ()",
        "NullReferenceException: Unhandled",
        "  at HarmonyLib.PatchProcessor.Patch ()",
        "  - POSTFIX Example.Two: Void Other.Mod.Process ()",
        "Conflicts with [brrainz.harmony]",
    ])["rows"]
    assert [r["pids"] for r in rows] == [[], [], ["brrainz.harmony"]]


def test_companion_uses_full_build_and_does_not_guess_from_duplicate_context(tmp_path):
    rows = [
        {"level": "INFO", "message": "Supports RimWorld 1.6"},
        {"level": "INFO", "message": "<color=#fff>[Startup] RimWorld 1.6.4871.591 rev12</color>"},
        {"level": "ERROR", "message": "NullReferenceException: Something broke\n[Ref 12345678] Duplicate stacktrace, see ref for original",
         "details": "  at Example.Two.Space.Method ()", "context": {"relatedModIds": ["Example.Two"]}},
        {"level": "EXCEPTION", "message": "Another issue", "details": " at HarmonyLib.PatchProcessor.Patch ()",
         "context": {"relatedModIds": ["brrainz.harmony"]}},
    ]
    result = analyze(tmp_path, list(map(json.dumps, rows)), filename="RimCrow_Realtime.log")
    assert result["version"] == "1.6.4871.591"
    assert [r["match"] for r in result["rows"]] == ["unresolved", "unresolved"]


def test_assembly_name_quotes_and_frame_offsets(tmp_path):
    library = tmp_path / "Assemblies"
    library.mkdir()
    (library / "RealLibrary.dll").touch()
    mods = [{"name": "Different Name", "package_id": "Example.Two", "path": str(tmp_path)}]
    rows = analyze(tmp_path, [
        "Could not load file or assembly 'RealLibrary, Version=1.0.0.0, Culture=neutral'",
        "Unhandled exception: test",
        "  at RealLibrary.Work.Do() [0x003f] in file:0",
        "Unhandled exception: test",
        "  at RealLibrary.Work.Do() [0X012A] in file:0",
    ], mods)["rows"]
    assert [r["pids"] for r in rows] == [["example.two"], ["example.two"]]
    assert rows[0]["match"] == "explicit" and rows[0]["kind"] == "missing"
    assert rows[1]["match"] == "stack" and rows[1]["count"] == 2


def test_conflict_links_both_the_versioned_source_tag_and_named_mod(tmp_path):
    rows = analyze(tmp_path, [
        '2026-12-19 14:00:00.007  WARN [Verse] [One Extended v2.3.5] Potential mod conflict: mod "Two Mods" patched a method',
        "Mod One Extended is incompatible with Two Mods.",
        "Mod One Extended Translation conflicts with Two Mods.",
        "Conflict: [One Extended v2.3.5] vs [Two Mods]",
    ])["rows"]
    assert [r["pids"] for r in rows] == [
        ["author.one.extended", "example.two"], ["author.one.extended", "example.two"],
        ["example.two"], ["author.one.extended", "example.two"],
    ]
    assert all(r["kind"] == "conflict" and r["match"] == "explicit" for r in rows)


def test_long_aliases_id_boundaries_and_tainted_urls(tmp_path):
    mods = MODS + [
        {"package_id": "ShortID", "name": "Short ID Mod"},
        {"package_id": "Unique.Real", "name": "One Extended v1.1"},
    ]
    rows = analyze(tmp_path, [
        "XML error: [ShortID]",
        "Error loading [One Extended v1.1]",
        "Error requesting https://example.two/file username@private.host",
        "Error submitting Authorization: Basic ZXhhbXBsZQ==",
        "Error setting cookie: id=one; private-value=example",
    ], mods)["rows"]
    assert [r["pids"] for r in rows] == [["shortid"], ["unique.real"], [], [], []]
    output = json.dumps(rows)
    for secret in ["username@", "ZXhhbXBsZQ", "private-value"]:
        assert secret not in output


def test_duplicate_frame_in_companion_uses_same_signature_and_sanitizes_details(tmp_path):
    rows = analyze(tmp_path, [json.dumps({
        "level": "EXCEPTION", "message": "Exception ticking Pawn_42",
        "details": "[Ref ABCD1234] Duplicate stacktrace, see ref for original",
        "context": {"relatedModIds": ["Example.Two"]},
    })] * 5, filename="RimCrow_Realtime-prev.log")["rows"]
    assert len(rows) == 1 and rows[0]["count"] == 5
    assert rows[0]["line"] == 1 and rows[0]["pids"] == []
    assert "ABCD1234" in rows[0]["detail"]


def test_repeated_companion_events_with_same_text_and_different_context(tmp_path):
    rows = analyze(tmp_path, [json.dumps({
        "level": "ERROR", "message": "Load failed", "count": count,
        "context": {"relatedModIds": [owner]},
    }) for owner, count in [
        ("author.one", 2), ("author.one", 4), ("example.two", 3), ("author.one", 1),
    ]], filename="RimCrow_Realtime.log")["rows"]
    assert [(r["line"], r["count"], r["pids"]) for r in rows] == [
        (1, 7, ["author.one"]), (3, 3, ["example.two"]),
    ]


def test_ordinary_parenthesized_errors_are_not_call_stack_frames(tmp_path):
    rows = analyze(tmp_path, [
        "Error (XML) in [Example.Two]",
        "Verse.Log:Error (string)",
        "Exception (System.NullReferenceException) in [Author.One]",
    ])["rows"]
    assert [(r["line"], r["kind"], r["pids"]) for r in rows] == [
        (1, "other", ["example.two"]), (3, "exception", ["author.one"]),
    ]


def test_adjacent_duplicate_ref_lines_count_independently(tmp_path):
    repeated = "[Ref ABCDEF12] Duplicate stacktrace, see ref for original"
    rows = analyze(tmp_path, ["NullReferenceException: test", repeated, repeated, repeated])["rows"]
    assert sum(row["count"] for row in rows) == 3
    assert all(row["match"] == "unresolved" for row in rows)


def test_key_binding_warnings_are_separate_from_mod_conflicts(tmp_path):
    rows = analyze(tmp_path, [
        "2026-12-19 14:00:00.007  WARN [Verse] Key binding conflict: action A and action B are both bound to X.",
        "KeyBinding conflict: two shortcuts on Q.",
        "Mod One Extended conflicts with Two Mods.",
    ])["rows"]
    assert [row["kind"] for row in rows] == ["keybinding", "keybinding", "conflict"]
    assert rows[0]["match"] == "unresolved"
