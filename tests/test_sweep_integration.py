import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from roundkey.gateway.service import Gateway
from support import FIXTURE


SWEEP_FILE = FIXTURE.with_name("sweep-window.json")
DEVICE = "collector-1"


class TestSweepIntegration(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.db = str(Path(self.temp.name) / "index.db")
        with Gateway(self.db) as gateway:
            gateway.load(FIXTURE)
            gateway.sweep_setup(json.loads(SWEEP_FILE.read_text(encoding="utf-8")))

    def cli(self, *args) -> dict:
        env = {"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"), "PATH": __import__("os").environ["PATH"]}
        result = subprocess.run(
            [sys.executable, "-m", "roundkey", "--db", self.db, "sweep", *args],
            capture_output=True, text=True, env=env, check=True,
        )
        return json.loads(result.stdout)

    def test_two_profile_windows_survive_restart_and_keep_real_codes(self):
        # night-01 starts on probe75; fast-gate source 76 is captured first.
        self.cli("program", DEVICE, "night-01", "probe75")
        first = self.cli("capture", DEVICE, "night-01", "fast-gate", "76")
        self.assertEqual((first["round"], first["code"]), ("probe75", 7))
        # night-02's probe78 request arrives while night-01 still waits.
        busy = subprocess.run(
            [sys.executable, "-m", "roundkey", "--db", self.db, "sweep",
             "program", DEVICE, "night-02", "probe78"],
            capture_output=True, text=True,
            env={"PYTHONPATH": str(Path(__file__).resolve().parents[1] / "src"),
                 "PATH": __import__("os").environ["PATH"]},
        )
        self.assertNotEqual(busy.returncode, 0)
        self.assertIn("device busy", busy.stderr)
        # service restart (fresh process), then the outstanding night-01 return
        late = self.cli("capture", DEVICE, "night-01", "clean-drain", "76")
        self.assertEqual((late["round"], late["code"]), ("probe75", 7))
        self.cli("finish", DEVICE, "night-01")
        delivered = self.cli("deliver", DEVICE, "night-01")
        self.assertEqual(delivered["dispatch"],
                         {"positive": ["fast-gate"], "negative": [], "deferred": ["clean-drain"]})
        self.assertEqual(self.cli("export", DEVICE, "night-01"), delivered)
        # window closed: the queued profile can now really collect night-02
        self.cli("program", DEVICE, "night-02", "probe78")
        next_reading = self.cli("capture", DEVICE, "night-02", "clean-drain", "76")
        self.assertEqual((next_reading["round"], next_reading["code"]), ("probe78", 6))
        with Gateway(self.db) as reader:
            stored = reader.sweep_status(DEVICE, "night-02")["captured"]
            self.assertEqual(stored, {"clean-drain": 6})

    def test_recommendation_adapts_to_other_registered_readings(self):
        # Raising fast-gate's floor to 78 makes probe75 unable to settle either
        # target (its code 7 band [75,84] straddles 78), while probe78's codes
        # still split cleanly. The recommendation must follow the new input.
        settings = json.loads(SWEEP_FILE.read_text(encoding="utf-8"))
        for target in settings["targets"]:
            if target["label"] == "fast-gate":
                target["floor"] = 78
        alt_db = str(Path(self.temp.name) / "alt.db")
        with Gateway(alt_db) as gateway:
            gateway.load(FIXTURE)
            gateway.sweep_setup(settings)
            plan = gateway.sweep_recommend(DEVICE, "night-01")
            self.assertEqual(plan["profile"], "probe78")
            self.assertTrue(all(row["resolves"] for row in plan["plan"]))
        # and the default fixture input still prefers probe75 for fast-gate
        with Gateway(self.db) as gateway:
            default = gateway.sweep_recommend(DEVICE, "night-01")
            self.assertEqual(default["profile"], "probe75")
            default_effects = {row["label"]: row for row in default["plan"]}
            self.assertTrue(default_effects["fast-gate"]["resolves"])
            self.assertFalse(default_effects["clean-drain"]["resolves"])


if __name__ == "__main__":
    unittest.main()
