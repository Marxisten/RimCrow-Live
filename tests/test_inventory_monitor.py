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
