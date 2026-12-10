from concurrent.futures import ThreadPoolExecutor
import json

from roundkey.__main__ import benchmark, demo, fuzz
from roundkey.gateway.service import Gateway
from roundkey.http import dispatch
from support import FIXTURE, FixtureCase, fixture, items


class TestGateway(FixtureCase):
    def test_demo_keeps_existing_normal_paths(self):
        result = demo()
        self.assertEqual(items(result["first"]), ["amber"])
        self.assertEqual(items(result["second"]), ["cedar"])
        self.assertEqual(items(result["easy"]), ["amber"])
        self.assertEqual(result["boot"]["active"]["revision"], 1)

    def test_reload_is_idempotent_and_does_not_restore_old_floor(self):
        self.gateway.set_floor("semantic", 80)
        result = self.gateway.load(FIXTURE)
        self.assertEqual(result["readings"], {"inserted": 0, "replayed": 12})
        self.assertEqual(result["active"]["floor"], 80)
        self.assertEqual(items(self.gateway.search("semantic", "q-route")), ["amber"])

    def test_failed_bundle_rolls_back_codebooks_and_releases(self):
        data = fixture()
        data["releases"][1]["name"] = "extra-index"
        data["books"].append({"round": "shift-pos", "width": 5, "shift": 5, "max_code": 7})
        data["readings"][0][-1] = 8
        path = self.location().with_suffix(".json")
        path.write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.gateway.load(path)
        with self.assertRaises(LookupError):
            self.gateway.catalog.load("extra-index")
        with self.assertRaises(LookupError):
            self.gateway.books.get("shift-pos")

    def test_http_routes_and_preview_share_durable_data(self):
        db = str(self.location())
        with Gateway(db) as gateway:
            gateway.load(FIXTURE)
        self.assertEqual(dispatch("GET", "/healthz", {}, db), (200, {"ok": True}))
        self.assertIn("/search", dispatch("GET", "/routes", {}, db)[1]["POST"])
        status, result = dispatch("POST", "/preview", {"tenant": "semantic", "release": "native-a", "query": "q-route"}, db)
        self.assertEqual(status, 200)
        self.assertEqual(result["totals"]["admit"], 3)
        page = dispatch("POST", "/search", {"tenant": "semantic", "query": "q-route", "size": 1}, db)[1]
        self.assertEqual(items(page), ["amber"])
        second = dispatch("POST", "/resume", {"tenant": "semantic", "query": "q-route", "cursor": page["cursor"]}, db)
        self.assertEqual(items(second[1]), ["cedar"])

    def test_http_maps_invalid_inputs_and_misses(self):
        db = str(self.location())
        self.assertEqual(dispatch("POST", "/search", {"size": 100}, db)[0], 400)
        self.assertEqual(dispatch("POST", "/status", {"tenant": "unknown"}, db)[0], 404)
        self.assertEqual(dispatch("POST", "/unregistered", {}, db)[0], 404)

    def test_serialized_reservations_do_not_oversubscribe(self):
        db = str(self.location())
        with Gateway(db) as writer:
            writer.load(FIXTURE)
            writer.activate("semantic", "micro-b")

        def reserve(name):
            with Gateway(db) as writer:
                return writer.reserve(name, 6)["reserved"]

        with ThreadPoolExecutor(max_workers=2) as pool:
            answers = list(pool.map(reserve, ("client-1", "client-2")))
        self.assertCountEqual(answers, [True, False])
        with Gateway(db) as reader:
            self.assertEqual(reader.inventory()["capacity"]["available"], 1)

    def test_lightweight_benchmark_and_replay(self):
        summary = benchmark(3)
        self.assertEqual(summary["runs"], 3)
        self.assertGreater(summary["p95_ms"], 0)
        self.assertGreater(summary["peak_bytes"], 0)
        self.assertTrue(fuzz(831, 2)["ok"])
