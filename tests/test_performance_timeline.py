"""Synthetic, time-stamped fixtures. No live game, credentials or saved profiles."""
import json
import tempfile
import unittest
from pathlib import Path

from backend.managers.performance_timeline import PerformanceTimeline, SourceChanged


def row(clock, text, level="INFO", day=23):
    return f"2026-12-{day} {clock}  {level} [Verse] {text}\n"


class TestPerformanceTimeline(unittest.TestCase):
    def setUp(self):
        home = tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.path = Path(home.name) / "Player.log"
        self.reader = PerformanceTimeline()

    def write(self, text):
        self.path.write_bytes(text.encode("utf8"))
        return self.reader.read(self.path)

    def test_separate_ui_gpu_memory_and_background_errors(self):
        view = self.write(
            "=== Waylith ===\n"
            + row("22:10:12.100", "Initializing new game with mods:")
            + row("22:10:13.105", "[TextureResidency] Device-local memory refused a 32.0 MiB allocation, "
                  "moved 1.00 GiB of textures out to retry it (attempt 1).", "WARN")
            + "Device-local VRAM: driver 6.10 GiB used / 4.90 GiB budget (free 0 B)\n"
            + "    at RimWorldWaylith.Imgui.ImGuiVulkanRenderer.UpdateTexture(T t)\n"
            + row("22:10:13.196", "[WPP] [124차 5 메모리 급증] <b>0.5초 만에 +2,697MB → Private 34,852MB</b>"
                  " · 남은 커밋 2,617MB · 틱 0 · 프레임 90,229")
            + row("22:10:13.202", "MissingMethodException", "ERROR")
            + "   at CONN.CompShield_EnergyMax.Postfix()\n"
            + "   - PREFIX Mod.DoGizmo\n"
            + row("22:10:13.203", "MissingMethodException", "ERROR")
            + row("22:10:18.999", "ArchitectIcons :: Furniture")
        )
        t = view["first"]
        self.assertEqual(view["latestGame"], t)
        series = view["series"]
        self.assertEqual(series["vram"], [[t + 1005, 1024, 3]])
        self.assertEqual(series["rise"], [[t + 1096, 2697, 6]])
        self.assertEqual(series["private"][0][1], 34852)
        self.assertEqual(series["commit"][0][1], 2617)
        self.assertEqual(series["errors"], [[t + 1102, 2, 7]])
        self.assertEqual(series["warnings"][0][2], 3)
        self.assertNotIn("click", series)
        self.assertNotIn("frame", series)
        self.assertNotIn("CONN", json.dumps(view))
        nearby = self.reader.context(self.path, view["session"], 6, 2)
        self.assertEqual([e["line"] for e in nearby["rows"]], [2, 3, 6, 7, 10])
        self.assertIn("ImGuiVulkanRenderer", nearby["rows"][1]["details"])
        self.assertIn("CONN", nearby["rows"][3]["details"])
        self.assertEqual(nearby["rows"][1]["kind"], "uiTexture")
        self.assertEqual(nearby["rows"][2]["kind"], "memory")
        self.assertEqual(nearby["rows"][3]["kind"], "error")

    def test_one_stall_not_three_and_unfinished_lower_bound(self):
        prefix = "[WPP] [125차 73 진단 · 게임 시간 멈춤] ★메인 스레드 "
        x = self.write(row("22:34:59.804", prefix + "응답 없음 20.6초")
                       + row("22:35:05.186", prefix + "여전히 응답 없음 26.0초"))
        self.assertEqual(x["series"]["stall"], [[x["last"], 26, 2, "open"]])
        with self.path.open("ab") as stream:
            stream.write(row("22:35:50.284", prefix + "다시 돎 · 응답 없던 시간 71.5초(메인이 직접 잰 값)").encode())
        y = self.reader.read(self.path)
        self.assertEqual(y["series"]["stall"], [[y["last"], 71.5, 3]])
        self.assertEqual(x["session"], y["session"])
        self.assertEqual(self.reader.read(self.path), y)

    def test_companion_json_midnight_and_invalid_data(self):
        self.path = self.path.with_name("RimCrow_Realtime.log")
        view = self.write("\ufeff" + json.dumps(dict(timestamp="2026-12-23 23:59:59.927", level="ERROR",
                                                message="A", details="at Foo.A()")) + "\n{broken\n"
                          + json.dumps(dict(timestamp="2026-12-24T00:00:00.003", level="WARNING", message="B")) + "\n")
        self.assertEqual(view["last"] - view["first"], 76)
        self.assertEqual(view["series"]["warnings"][0][2], 3)
        self.assertEqual(len(self.reader.context(self.path, view["session"], 3, 2)["rows"]), 2)
        self.assertEqual(self.write("unclocked error\n")["series"], {})
        self.assertEqual(self.write("")["first"], 0)

    def test_no_stale_line_or_false_interval_on_rotate_and_truncate(self):
        view = self.write(row("12:00:00", "old", "WARN") + row("12:01:00", "middle", "ERROR"))
        with self.path.open("ab") as f:
            f.write(row("12:02:00", "new", "ERROR").encode())
        hist = self.reader.read(self.path)
        self.assertEqual(view["session"], hist["session"])
        self.assertEqual(len(hist["series"]["errors"]), 2)
        self.assertNotIn("stall", hist["series"])
        self.assertEqual(self.reader.context(self.path, view["session"], 1, 5)["rows"][0]["message"], "old")
        self.path.write_bytes(row("13:00:00", "replacement"*35, "WARN").encode())
        with self.assertRaises(SourceChanged):
            self.reader.context(self.path, hist["session"], 1, 2)
        new = self.reader.read(self.path)
        self.assertNotEqual(new["session"], hist["session"])
        with self.assertRaises(SourceChanged):
            self.reader.context(self.path, new["session"], 99999, 2)

    def test_log_rotates_between_last_record_and_fingerprint(self):
        from unittest.mock import patch
        with patch("backend.managers.performance_timeline._fingerprint", return_value=None):
            with self.assertRaises(SourceChanged):
                self.write(row("12:00:00", "previous", "WARN"))
        self.assertEqual(self.write(row("13:00:00", "fresh", "ERROR"))["series"]["errors"][0][1], 1)

    def test_peak_preserved_across_bucket_edges_and_zoom(self):
        lines = [row(f"00:{n//60:02}:{n%60:02}.023", f"Error {n}", "ERROR") * (9 if n == 650 else 1)
                 for n in range(3600)]
        view = self.write("".join(lines))
        self.assertLessEqual(len(view["series"]["errors"]), 900)
        peak = max(view["series"]["errors"], key=lambda p: p[1])
        self.assertEqual(peak, [view["first"] + 650000, 9, 651])
        zoom = self.reader.read(self.path, peak[0] - 2000, peak[0] + 2000)
        self.assertEqual(len(zoom["series"]["errors"]), 5)
        self.assertEqual(len(self.reader.context(self.path, view["session"], 651, 2)["rows"]), 13)

    def test_context_bounded_and_keeps_both_sides(self):
        view = self.write(row("03:21:00.100", "repeated", "ERROR") * 800
                          + row("03:21:00.200", "center", "WARNING")
                          + row("03:21:00.304", "after", "ERROR") * 800)
        context = self.reader.context(self.path, view["session"], 801, 5)
        self.assertLessEqual(len(context["rows"]), 81)
        self.assertGreater(context["omitted"], 0)
        self.assertEqual(context["rows"][len(context["rows"]) // 2]["line"], 801)
        self.assertIn("after", context["rows"][-1]["message"])
        self.assertNotIn("repeated", str(view))

    def test_sidecar_identity_midnight_and_click_without_log_entry(self):
        data = ("=== Waylith log ===\nStarted:   2026-12-23 23:57:17.890 +08:00\nProcess:   pid 12345\n"
                + row("23:59:58.900", "hello") + row("00:00:00.100", "later", "WARN", 24))
        first = self.write(data)
        folder = self.path.parent / "RimCrowTiming"
        folder.mkdir()
        (folder / "20261223235717890-913.jsonl").write_text('{"kind":"click","time":"2026-12-23 23:59:58","ms":888}\n')
        self.assertEqual(self.reader.read(self.path), first)
        path = folder / "20261223235717890-12345.jsonl"
        path.write_bytes(b'{"kind":"click","time":"2026-12-23 23:59:59.960","target":"thing:Steel","ms":127.3}\n'
                         b'{"kind":"frame","time":"2026-12-24 00:00:09.012","ms":5.1}\n'
                         b'{"kind":"frame","time":"2026-12-24 00:00:04.017","ms":-128}\n'
                         b'{"kind":"click","time":"2026-12-24 00:00:09.990","ms":42')
        x = self.reader.read(self.path)
        self.assertEqual(x["series"]["click"], [[x["first"]+1060, 127.3, -1, "thing:Steel"]])
        self.assertEqual(len(x["series"]["frame"]), 1)
        self.assertEqual([r["line"] for r in self.reader.context(self.path, x["session"], -1, 2)["rows"]], [4, 5])
        self.assertEqual(self.reader.context(self.path, x["session"], -2, 2)["rows"], [])
        with path.open("ab") as f:
            f.write(b'}\n')
        self.assertEqual(len(self.reader.read(self.path)["series"]["click"]), 2)
        path.write_text("rotated\n")
        with self.assertRaises(SourceChanged):
            self.reader.context(self.path, x["session"], -1, 2)

    def test_close_points_and_gpu_fallback_have_separate_lines(self):
        x = self.write(row("01:00:00", "init")
                       + row("03:00:00.111", "[TextureResidency] moved 123.0 MiB of textures out", "WARN")
                       + row("03:00:00.333", "[TextureResidency] moved 710.1 MiB of textures out", "WARN")
                       + row("03:00:00.380", "[Vulkan] Memory refused 'CameraTextureBake.Depth_6144x6144' (288.0 MiB) "
                             "even after trying to free up memory.", "WARN")
                       + "    at Verse.PawnRenderer.RenderPawnAt()\n")
        self.assertEqual([p[2] for p in x["series"]["vram"]], [2,3])
        rows = self.reader.context(self.path, x["session"], 3, 5)["rows"]
        self.assertEqual(rows[-1]["kind"], "gpuFallback")
        self.assertEqual(x["series"]["warnings"][0][1], 3)

    def test_zoom_current_game_and_search_near_timing_separately(self):
        x = self.write("=== Waylith log ===\nStarted:   2026-12-23 23:57:17.890 +08:00\nProcess:   pid 12345\n"
                       + row("23:57:19.900", "older", "WARN")
                       + row("23:58:30.100", "Initializing new game with mods:")
                       + row("23:58:38.100", "game", "WARN"))
        folder = self.path.parent / "RimCrowTiming"
        folder.mkdir()
        path = folder / "20261223235717890-12345.jsonl"
        path.write_bytes(b'{"kind":"click","time":"2026-12-23 23:58:38.960","target":"thing:Steel","ms":127.3}\n'
                         b'{"kind":"frame","time":"2026-12-23 23:58:39.012","ms":156.1}\n')
        y = self.reader.read(self.path, -1)
        self.assertEqual(y["start"], x["latestGame"])
        self.assertEqual(len(y["series"]["warnings"]), 1)
        near = self.reader.context(self.path, y["session"], 6, 2)
        self.assertEqual(near["nearClicks"][0][3], "thing:Steel")
        self.assertEqual(near["maxFrame"][1], 156.1)
        self.assertEqual(near["omitted"], 0)
        self.assertEqual(self.reader.read(self.path, -2)["last"], y["last"])
