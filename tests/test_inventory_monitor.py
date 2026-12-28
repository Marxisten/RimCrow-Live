import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from backend.scanner.inventory_monitor import InventoryMonitor


class InventoryMonitorTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.scope = ("default", (str(self.root),))
        self.events = []
        self.monitor = InventoryMonitor(lambda: self.scope, self.events.append, "_Link_")
        self.monitor.poll()

    def install(self, item):
        about = self.root / str(item) / "About" / "About.xml"
        about.parent.mkdir(parents=True, exist_ok=True)
        about.write_text("<ModMetaData/>", encoding="utf-8")
        return about

    def settle(self):
        self.monitor.poll()
        self.monitor.poll()

    def test_delayed_download_and_collection_arrive_in_waves(self):
        (self.root / "123").mkdir()
        self.settle()
        self.assertEqual(self.events, [])
        self.install(123)
        self.settle()
        self.assertEqual(self.events, ["default"])
        self.install(234)
        self.monitor.poll()
        self.install(345)
        self.settle()
        self.settle()
        self.assertEqual(self.events, ["default", "default"])

    def test_delete_reinstall_update_and_disable(self):
        about = self.install(123)
        self.monitor.acknowledge()
        self.settle()
        self.assertEqual(self.events, [])
        shutil.rmtree(about.parents[1])
        self.settle()
        self.install(123)
        self.settle()
        about.write_text("<ModMetaData><name>Changed</name></ModMetaData>", encoding="utf-8")
        self.settle()
        about.rename(about.with_suffix(".xml.disabled"))
        self.settle()
        self.assertEqual(self.events, ["default"] * 4)

    def test_skip_managed_links_and_reset_on_profile_change(self):
        self.install("_Link_123")
        self.settle()
        self.install(123)
        self.monitor.poll()
        self.scope = ("secondary", (str(self.root),))
        self.settle()
        self.assertEqual(self.events, [])
        self.install(456)
        self.settle()
        self.assertEqual(self.events, ["secondary"])

    def test_inaccessible_root_is_not_reported_as_empty(self):
        self.install(123)
        self.monitor.acknowledge()
        with patch("os.scandir", side_effect=PermissionError()):
            self.settle()
        self.settle()
        self.assertEqual(self.events, [])

    def test_continuous_batch_does_not_starve_refresh(self):
        for i in range(12):
            self.install(i)
            self.monitor.poll()
        self.assertGreater(len(self.events), 0)
        self.assertLess(len(self.events), 5)

    def test_staging_dirs_are_never_inventory_and_a_batch_flushes_once(self):
        busy = [True]
        monitor = InventoryMonitor(lambda: self.scope, self.events.append, "_Link_", busy=lambda: busy[0])
        busy[0] = False
        monitor.poll()
        for suffix in ("tmp", "backup"):
            self.install("123.__sync_" + suffix + "_" + "a" * 32)
        monitor.poll()
        monitor.poll()
        self.assertEqual(self.events, [])
        busy[0] = True
        for i in range(20):
            self.install(i)
            monitor.poll()
        self.assertEqual(self.events, [])
        busy[0] = False
        for _ in range(4):
            monitor.poll()
        self.assertEqual(self.events, ["default"])
        self.install("my.__sync_tmp_notes")
        monitor.poll()
        monitor.poll()
        self.assertEqual(self.events, ["default", "default"])

    @unittest.skipUnless(__import__('os').name == "nt", "Windows notifications")
    def test_invalid_watch_handle_does_not_prevent_recovery(self):
        import win32file
        monitor = InventoryMonitor(lambda: self.scope, self.events.append, "_Link_")
        monitor._watches["offline"] = object()
        with patch.object(win32file, "FindCloseChangeNotification",
                          side_effect=win32file.error(6, "FindCloseChangeNotification", "invalid handle")):
            monitor._close_watches()
        self.assertFalse(monitor._watches)

    @unittest.skipUnless(__import__('os').name == "nt", "Windows notifications")
    def test_idle_watch_skips_tree_walk_and_observes_edits(self):
        import win32event
        monitor = InventoryMonitor(lambda: self.scope, self.events.append, "_Link_")
        self.addCleanup(monitor.stop)
        about = self.install(123)
        with patch.object(monitor, "_snapshot", wraps=monitor._snapshot) as snapshots:
            monitor.poll(automatic=True)
            # Some volumes deliver the initial directory creation notification late.
            # Simulate a quiet interval, then test real delivery for the edit below.
            with patch.object(win32event, "WaitForSingleObject", return_value=win32event.WAIT_TIMEOUT):
                monitor.poll(automatic=True)
                monitor.acknowledge()
            self.assertEqual(snapshots.call_count, 1)
            about.write_text("<ModMetaData><name>Changed</name></ModMetaData>")
            watch = monitor._watches[str(self.root)]
            self.assertEqual(win32event.WaitForSingleObject(watch, 2000), win32event.WAIT_OBJECT_0)
            monitor.poll(automatic=True)
            monitor.poll(automatic=True)
            self.assertEqual(self.events, ["default"])
            with patch.object(win32event, "WaitForSingleObject", return_value=win32event.WAIT_TIMEOUT):
                monitor.poll(automatic=True)
            self.assertEqual(snapshots.call_count, 3)
            monitor._next_safety_check = 0
            monitor.poll(automatic=True)
            self.assertEqual(snapshots.call_count, 4)
            self.assertEqual(self.events, ["default"])
