from roundkey.gateway.service import Gateway
from support import FIXTURE, FixtureCase, fixture


class TestTelemetry(FixtureCase):
    def test_replays_are_idempotent_and_permutation_invariant(self):
        baseline = self.gateway.telemetry.describe("micro-b", "q-route")
        readings = fixture()["readings"]
        response = self.gateway.ingest(list(reversed(readings)))
        self.assertEqual(response, {"inserted": 0, "replayed": len(readings)})
        self.assertEqual(self.gateway.telemetry.describe("micro-b", "q-route"), baseline)

    def test_chunking_equivalent_to_one_import(self):
        saved = self.gateway.telemetry.describe("micro-b", "q-route")
        with Gateway() as other:
            raw = fixture()
            for release in raw["releases"]:
                other.stage(release)
            for book in raw["books"]:
                other.register_round(book)
            counts = 0
            for index in range(0, len(raw["readings"]), 5):
                counts += other.ingest(raw["readings"][index:index + 5])["inserted"]
            self.assertEqual(counts, len(raw["readings"]))
            self.assertEqual(other.telemetry.describe("micro-b", "q-route"), saved)

    def test_collision_rolls_back_other_rows_in_batch(self):
        fresh = ["micro-b", "q-easy", "amber", "a2", "left", 7]
        collision = ["micro-b", "q-easy", "amber", "a2", "base", 5]
        with self.assertRaisesRegex(ValueError, "conflicting round"):
            self.gateway.ingest([fresh, collision])
        self.assertEqual(self.gateway.ingest([fresh]), {"inserted": 1, "replayed": 0})
        self.assertEqual(self.gateway.telemetry.release_counts("micro-b")["stored"], {"base": 7, "left": 6})

    def test_unregistered_round_and_out_of_range_code(self):
        with self.assertRaisesRegex(LookupError, "unknown round"):
            self.gateway.ingest([["micro-b", "q-route", "cedar", "c2", "other", 7]])
        with self.assertRaisesRegex(ValueError, "code must"):
            self.gateway.ingest([["micro-b", "q-route", "cedar", "c2", "left", 8]])
        self.assertEqual(len(self.gateway.telemetry.rows("micro-b", "q-route")), 10)

    def test_cross_query_and_exact_release_rows_rejected(self):
        for release, query, item in (("micro-b", "q-easy", "cedar"), ("native-a", "q-route", "dune")):
            bad = [release, query, item, "a2", "base", 7]
            with self.subTest(bad=bad), self.assertRaisesRegex(ValueError, "no compact candidate"):
                self.gateway.ingest([bad])

    def test_old_vector_retained_in_audit_only(self):
        report = self.gateway.telemetry.describe("micro-b", "q-route")
        self.assertEqual(report["stale"], 1)
        actual = [row["vector"] for row in report["rows"] if row["item"] == "cedar"]
        self.assertCountEqual(actual, ["c0", "c2"])
        coverage = self.gateway.coverage("micro-b")["queries"]["q-route"]
        self.assertEqual(coverage, {"with_capture": 5, "stale_vectors": 1, "no_capture": []})

    def test_empty_batch_and_reopen(self):
        location = str(self.location())
        with Gateway(location) as writer:
            writer.load(FIXTURE)
            self.assertEqual(writer.ingest([]), {"inserted": 0, "replayed": 0})
        with Gateway(location) as reader:
            report = reader.telemetry.describe("micro-b", "q-easy")
            self.assertEqual(report["rounds"], {"base": 2})
            self.assertEqual(report["stale"], 0)

    def test_list_and_object_readings_have_the_same_replay_identity(self):
        value = ["micro-b", "q-easy", "birch", "b2", "left", 2]
        keys = ("release", "query", "item", "vector", "round", "code")
        record = dict(zip(keys, value))
        self.assertEqual(self.gateway.ingest([record, value]), {"inserted": 1, "replayed": 1})
        actual = self.gateway.telemetry.describe("micro-b", "q-easy")
        self.assertEqual(actual["rounds"], {"base": 2, "left": 1})
        self.assertIn(record, actual["rows"])
        with self.assertRaisesRegex(ValueError, "record fields"):
            self.gateway.ingest([dict(record, malformed=True)])
