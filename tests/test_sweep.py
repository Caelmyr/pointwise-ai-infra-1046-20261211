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

    def test_capture_keeps_run_profile_when_shared_register_points_elsewhere(self):
        # Reproduces the cross-window mix-up: night-01 is still waiting for a
        # return when another window's request changes the shared register.
        self.setup_sweep()
        self.gateway.sweep_program(DEVICE, "night-01", "probe75")
        self.gateway.sweep_capture(DEVICE, "night-01", "fast-gate", 76)
        # the next window's request must be refused while night-01 is open
        with self.assertRaisesRegex(ValueError, "device busy"):
            self.gateway.sweep_program(DEVICE, "night-02", "probe78")
        # outstanding night-01 return still encodes with the run's probe75 grid
        late = self.gateway.sweep_capture(DEVICE, "night-01", "clean-drain", 76)
        self.assertEqual((late["round"], late["code"]), ("probe75", 7))
        self.gateway.sweep_finish(DEVICE, "night-01")
        # only after close can the next window collect under the new profile
        self.gateway.sweep_program(DEVICE, "night-02", "probe78")
        next_reading = self.gateway.sweep_capture(DEVICE, "night-02", "clean-drain", 76)
        self.assertEqual((next_reading["round"], next_reading["code"]), ("probe78", 6))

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

    def test_preview_reports_distinct_floors_as_review_until_evidence_arrives(self):
        self.setup_sweep()
        review = {row["label"]: row for row in self.gateway.sweep_preview(DEVICE)["targets"]}
        for label in ("fast-gate", "clean-drain"):
            self.assertEqual(review[label]["status"], "review")
            self.assertEqual((review[label]["score_low"], review[label]["score_high"]), (70, 79))
            self.assertEqual(review[label]["evidence"][0]["round"], "base")

    def test_recommend_prefers_resolving_fast_gate_and_replays_locked_choice(self):
        self.setup_sweep()
        plan = self.gateway.sweep_recommend(DEVICE, WINDOW)
        self.assertEqual(plan["profile"], "probe75")
        self.assertFalse(plan["locked"])
        effects = {row["label"]: row for row in plan["plan"]}
        self.assertTrue(effects["fast-gate"]["resolves"])
        self.assertFalse(effects["clean-drain"]["resolves"])
        self.gateway.sweep_program(DEVICE, WINDOW, "probe75")
        locked = self.gateway.sweep_recommend(DEVICE, WINDOW)
        self.assertTrue(locked["locked"])
        self.assertEqual(locked["profile"], "probe75")

    def test_probe78_round_clears_clean_drain_review_in_its_own_window(self):
        self.setup_sweep()
        self.gateway.sweep_program(DEVICE, "night-02", "probe78")
        self.gateway.sweep_capture(DEVICE, "night-02", "fast-gate", 76)
        self.gateway.sweep_capture(DEVICE, "night-02", "clean-drain", 76)
        self.gateway.sweep_finish(DEVICE, "night-02")
        dispatch = self.gateway.sweep_deliver(DEVICE, "night-02")["dispatch"]
        # probe78 code 6 band [68,77] intersected with existing evidence:
        # amber [70,77] stays below the 78 floor; cedar [70,77] still straddles 75
        self.assertEqual(dispatch, {"positive": [], "negative": ["clean-drain"],
                                    "deferred": ["fast-gate"]})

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

    def test_http_enforces_busy_window_and_shares_delivery_rules(self):
        db = str(self.location())
        with Gateway(db) as gateway:
            gateway.load(FIXTURE)
            self.setup_sweep(gateway)
        run = {"device": DEVICE, "window": WINDOW}
        self.assertEqual(dispatch("POST", "/sweep/program", dict(run, profile="probe75"), db)[0], 200)
        good = dict(run, target="fast-gate", native_score=76)
        self.assertEqual(dispatch("POST", "/sweep/capture", good, db)[1]["code"], 7)
        # next-window programming is rejected through HTTP while night-01 waits
        blocked = dispatch("POST", "/sweep/program",
                           {"device": DEVICE, "window": "night-02", "profile": "probe78"}, db)
        self.assertEqual(blocked[0], 400)
        self.assertIn("device busy", blocked[1]["error"])
        for target in ("clean-drain",):
            dispatch("POST", "/sweep/capture", dict(run, target=target, native_score=76), db)
        dispatch("POST", "/sweep/finish", run, db)
        status, delivered = dispatch("POST", "/sweep/deliver", run, db)
        self.assertEqual(status, 200)
        self.assertEqual(delivered["dispatch"],
                         {"positive": ["fast-gate"], "negative": [], "deferred": ["clean-drain"]})
        self.assertEqual(dispatch("POST", "/sweep/export", run, db)[1], delivered)
        # retry after close succeeds and the new profile really drives capture
        status, programmed = dispatch("POST", "/sweep/program",
                                      {"device": DEVICE, "window": "night-02", "profile": "probe78"}, db)
        self.assertEqual(status, 200)
        status, captured = dispatch("POST", "/sweep/capture",
                                    {"device": DEVICE, "window": "night-02", "target": "fast-gate",
                                     "native_score": 76}, db)
        self.assertEqual((captured["round"], captured["code"]), ("probe78", 6))
