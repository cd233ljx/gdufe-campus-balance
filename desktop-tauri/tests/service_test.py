"""No network, browser, login sessions, email delivery or tray icons."""
import json
from datetime import datetime, timedelta
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from bridge.service import Service, DesktopStore
from cardsclaim.desktop.catalog import selection_params
from cardsclaim.desktop.controller import default_config
from cardsclaim.desktop.model import TZ


class ServiceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.store = DesktopStore(root=Path(temp.name))
        self.service = Service(self.store)
        self.addCleanup(self.service.network.close)

    def seed(self):
        cfg = default_config()
        cfg["items"] = ["electricity"]
        cfg["room_labels"] = {"electricity": "Test 312"}
        cfg["params"] = {"electricity": selection_params(
            "electricity", {"campus": "1", "building":"2", "room":"312"})}
        self.service.controller.commit_login((cfg, "test-only-secret", {
            "electricity":{"amount":"12.5","unit":"度"}}))

    def test_snapshot_excludes_private_fields(self):
        self.seed()
        s = self.service.snapshot()
        self.assertTrue(s["connected"])
        self.assertNotIn("test-only-secret",json.dumps(s))
        self.assertNotIn("params",json.dumps(s))
        self.assertNotIn(b"test-only-secret",(self.store.root/"account").read_bytes())
        self.assertEqual(s["balances"], {"electricity":"12.5"})

    def test_encrypted_network_config(self):
        req = dict(account="synthetic", password="synthetic-pw", interval=45, enabled=False)
        result = self.service.dispatch("network",req)
        self.assertTrue(result["network"]["configured"])
        self.assertNotIn("synthetic",json.dumps(result))
        self.assertNotIn(b"synthetic",(self.store.root/"campus-network").read_bytes())
        self.assertFalse((self.store.root/"network.json").exists())
        self.assertEqual(Service(self.store).network.snapshot()["check_interval"],45)

    def test_legacy_network_settings_are_migrated_only_after_verification(self):
        file = self.store.root / "network.json"
        original = dict(student_id="synthetic", password="synthetic-pw", auto_login=False,
                        check_interval=40)
        file.write_text(json.dumps(original), encoding="utf-8")
        with patch.object(self.store, "write", side_effect=OSError("disk full")):
            Service(self.store)
        self.assertTrue(file.exists())
        migrated = Service(self.store)
        self.assertFalse(file.exists())
        self.assertEqual(migrated.network.snapshot(), original)
        self.assertNotIn(b"synthetic-pw", (self.store.root / "campus-network").read_bytes())
        self.assertEqual(Service(self.store).network.snapshot(), original)

    def test_update_requires_matching_server_release(self):
        self.service.host_pid = 456
        release = dict(version="1.2.3", notes="test", url="trusted", sha256="digest")
        with patch("bridge.service.updater.current_version", return_value="1.2.2"), \
             patch("bridge.service.updater.check_update", return_value=release), \
             patch("bridge.service.updater.prepare") as prepare, \
             patch("bridge.service.updater.launch") as launch:
            self.service.dispatch("check_update", {})
            with self.assertRaises(ValueError):
                self.service.dispatch("install_update", {"version":"1.2.4"})
            prepare.assert_not_called()
            self.service.dispatch("install_update", {"version":"1.2.3", "url":"untrusted"})
            self.assertEqual(prepare.call_args.args[0], release)
            self.assertEqual(prepare.call_args.kwargs["host_pid"], 456)
            launch.assert_called_once()

    def test_low_episode_ack_and_settings(self):
        self.seed()
        with patch("bridge.service.app.check",side_effect=AssertionError("already current")):
            note = self.service.tick()["notices"]
            self.assertIn("electricity",note)
            self.service.dispatch("ack",{"electricity":"outdated"})
            self.assertEqual(self.service.tick()["notices"],note)
            self.service.dispatch("ack",note)
            self.assertFalse(self.service.tick()["notices"])
            self.service.dispatch("settings",{"electricity":"25"})
            self.assertFalse(self.service.tick()["notices"])
            self.service.dispatch("settings",{"electricity":""})
            self.assertIsNone(self.service.snapshot()["thresholds"]["electricity"])
            self.service.dispatch("settings",{"electricity":"18"})
            self.assertTrue(self.service.tick()["notices"])

    def test_history_and_trend(self):
        self.seed()
        now = datetime.now(TZ)
        for hour in range(80,0,-1):
            t = now-timedelta(hours=hour)
            name = "history-"+t.date().isoformat()
            row = dict(item="electricity",room="Test 312",amount=str(12.5+hour*.2),status="ok",unit="度")
            self.store.write(name,[dict(time=t.isoformat(),source="automatic",rows=[row])]+self.store.read(name,[]))
        trend = self.service.dispatch("trend",{"days":7})
        self.assertEqual(len(trend["points"]),81)
        self.assertAlmostEqual(trend["rate"],4.8,places=2)
        self.assertTrue(trend["crossing"])
        self.assertEqual(len(trend["forecast"]),4)
        page = self.service.dispatch("history",dict(start=(now-timedelta(days=5)).date().isoformat(),
            end=now.date().isoformat(),page=0,item="electricity"))
        self.assertEqual(page["total"],81)
        self.assertEqual(len(page["records"]),12)
        self.assertNotIn("meter_id",json.dumps(page))

    def test_confirm_rooms_builds_only_valid_fields(self):
        rows = {"electricity": {"selected":{"campus":"1","building":"2","room":"3","unexpected":"drop"},"label":"2 · 3"}}
        with patch.object(self.service.controller, "finish_rooms") as finish:
            self.service.dispatch("confirm",{"rows":rows})
            params = finish.call_args.args[0]["params"]["electricity"]
            self.assertEqual(params["room"],"3")
            self.assertNotIn("unexpected",params)

    def test_empty_profile_never_queries_campus(self):
        with patch("bridge.service.app.check", side_effect=AssertionError()):
            self.assertFalse(self.service.tick()["snapshot"]["connected"])
        with self.assertRaises(ValueError):
            self.service.dispatch("anything", {})


if __name__ == "__main__":
    unittest.main()
