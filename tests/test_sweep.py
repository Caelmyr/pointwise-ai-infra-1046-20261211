import json

from roundkey.gateway.service import Gateway
from roundkey.http import dispatch
from support import FIXTURE, FixtureCase


SWEEP_FILE = FIXTURE.with_name("sweep-window.json")
DEVICE = "collector-1"
WINDOW = "night-01"


class TestSweep(FixtureCase):
    def setup_sweep(self, gateway=None):
        if gateway is None:
            gateway = self.gateway
        settings = json.loads(SWEEP_FILE.read_text(encoding="utf-8"))
        return gateway.sweep_setup(settings)

    def test_device_setup_preserves_target_and_profile_scope(self):
        self.assertTrue(self.setup_sweep()["configured"])
        self.assertFalse(self.setup_sweep()["configured"])
        review = self.gateway.sweep_preview(DEVICE)
        self.assertEqual([(item["label"], item["floor"]) for item in review["targets"]],
                         [("clean-drain", 78), ("fast-gate", 75)])
        settings = json.loads(SWEEP_FILE.read_text(encoding="utf-8"))
        settings["targets"][0]["vector"] = "stale"
        with self.assertRaisesRegex(ValueError, "target not in"):
            self.gateway.sweep_setup(settings)

    def test_single_program_scope_and_replayed_request(self):
        self.setup_sweep()
        programmed = self.gateway.sweep_program(DEVICE, WINDOW, "probe75")
        self.assertFalse(programmed["replayed"])
        self.assertEqual(programmed["profile"], "probe75")
        self.assertTrue(self.gateway.sweep_program(DEVICE, WINDOW, "probe75")["replayed"])
        with self.assertRaisesRegex(ValueError, "already programmed"):
            self.gateway.sweep_program(DEVICE, WINDOW, "probe78")
        with self.assertRaisesRegex(ValueError, "not supported"):
            self.gateway.sweep_program(DEVICE, "unknown", "probe75")

    def test_capture_uses_programmed_round_and_does_not_store_native_score(self):
        self.setup_sweep()
        self.gateway.sweep_program(DEVICE, WINDOW, "probe78")
        response = self.gateway.sweep_capture(DEVICE, WINDOW, "clean-drain", 76)
        self.assertEqual(response, {"window": WINDOW, "target": "clean-drain", "round": "probe78",
                                    "code": 6, "stored": True})
        replay = self.gateway.sweep_capture(DEVICE, WINDOW, "clean-drain", 76)
        self.assertFalse(replay["stored"])
        observed = self.gateway.telemetry.describe("micro-b", "q-easy")["rows"]
        captured, = [row for row in observed if row["round"] == "probe78"]
        self.assertNotIn("native_score", captured)
        self.assertEqual((captured["item"], captured["vector"], captured["code"]), ("amber", "a2", 6))

    def test_done_window_requires_both_returns(self):
        self.setup_sweep()
        self.gateway.sweep_program(DEVICE, WINDOW, "probe75")
        self.gateway.sweep_capture(DEVICE, WINDOW, "fast-gate", 76)
        self.assertEqual(self.gateway.sweep_status(DEVICE, WINDOW)["missing"], ["clean-drain"])
        with self.assertRaisesRegex(ValueError, "before all sweep targets"):
            self.gateway.sweep_finish(DEVICE, WINDOW)
        with self.assertRaisesRegex(ValueError, "finish the sweep"):
            self.gateway.sweep_deliver(DEVICE, WINDOW)
        self.assertFalse(self.gateway.sweep_status(DEVICE, WINDOW)["closed"])

    def test_conflicting_code_rolls_back_capture(self):
        self.setup_sweep()
        self.gateway.sweep_program(DEVICE, WINDOW, "probe75")
        self.gateway.sweep_capture(DEVICE, WINDOW, "fast-gate", 76)
        with self.assertRaisesRegex(ValueError, "different code already received"):
            self.gateway.sweep_capture(DEVICE, WINDOW, "fast-gate", 71)
        self.assertEqual(self.gateway.sweep_status(DEVICE, WINDOW)["captured"], {"fast-gate": 7})
        logged = self.gateway.telemetry.describe("micro-b", "q-route")["rows"]
        self.assertEqual([(item["item"], item["code"]) for item in logged if item["round"] == "probe75"],
                         [("cedar", 7)])

    def test_clear_scope_dispatch_and_export_survive_reopen(self):
        db = str(self.location())
        with Gateway(db) as writer:
            writer.load(FIXTURE)
            cfg = json.loads(SWEEP_FILE.read_text(encoding="utf-8"))
            for row in cfg["targets"]:
                row["floor"] = 60
            writer.sweep_setup(cfg)
            writer.sweep_program(DEVICE, WINDOW, "probe75")
            writer.sweep_capture(DEVICE, WINDOW, "fast-gate", 76)
            writer.sweep_capture(DEVICE, WINDOW, "clean-drain", 76)
            writer.sweep_finish(DEVICE, WINDOW)
            bundle = writer.sweep_deliver(DEVICE, WINDOW)
        self.assertEqual(bundle["dispatch"], {"positive": ["clean-drain", "fast-gate"],
                                               "negative": [], "deferred": []})
        with Gateway(db) as reader:
            self.assertEqual(reader.sweep_export(DEVICE, WINDOW), bundle)
            self.assertEqual(reader.sweep_deliver(DEVICE, WINDOW), bundle)

    def test_http_and_cli_service_use_same_capture(self):
        db = str(self.location())
        with Gateway(db) as gateway:
            gateway.load(FIXTURE)
            self.setup_sweep(gateway)
        run = {"device": DEVICE, "window": WINDOW}
        self.assertEqual(dispatch("POST", "/sweep/program", dict(run, profile="probe75"), db)[0], 200)
        invalid = dict(run, target="fast-gate", native_score=101)
        self.assertEqual(dispatch("POST", "/sweep/capture", invalid, db)[0], 400)
        good = dict(run, target="fast-gate", native_score=76)
        status, payload = dispatch("POST", "/sweep/capture", good, db)
        self.assertEqual(status, 200)
        self.assertEqual(payload["code"], 7)
        with Gateway(db) as gateway:
            self.assertEqual(gateway.sweep_status(DEVICE, WINDOW)["captured"], {"fast-gate": 7})

    def test_drained_device_can_capture_next_window_in_new_profile(self):
        self.setup_sweep()
        self.gateway.sweep_program(DEVICE, WINDOW, "probe75")
        first = self.gateway.sweep_capture(DEVICE, WINDOW, "fast-gate", 76)
        second = self.gateway.sweep_capture(DEVICE, WINDOW, "clean-drain", 76)
        self.assertEqual((first["code"], second["code"]), (7, 7))
        self.gateway.sweep_finish(DEVICE, WINDOW)
        self.gateway.sweep_program(DEVICE, "night-02", "probe78")
        next_reading = self.gateway.sweep_capture(DEVICE, "night-02", "fast-gate", 76)
        self.assertEqual((next_reading["round"], next_reading["code"]), ("probe78", 6))
        self.assertTrue(self.gateway.sweep_status(DEVICE, WINDOW)["closed"])
