from roundkey.qualification.service import Qualification
from roundkey.qualification.contracts import View
from support import FIXTURE, FixtureCase, compact, fixture


class TestRangeDiagnosis(FixtureCase):
    def diagnose(self, release="micro-b", query="q-route", floor=75):
        rows = self.gateway.qualification.diagnose(release, query, floor)
        return {(row.item, row.vector): row for row in rows}

    def test_code_decodes_to_native_band_and_floor_inclusive_admits(self):
        rows = self.diagnose(floor=70)
        cedar = rows[("cedar", "c2")]
        self.assertEqual((cedar.score_low, cedar.score_high), (70, 79))
        self.assertEqual(cedar.status, "admit")  # band starts exactly on the floor
        rows_75 = self.diagnose(floor=75)
        self.assertEqual(rows_75[("cedar", "c2")].status, "review")  # 70..79 straddles 75
        rows_80 = self.diagnose(floor=80)
        self.assertEqual(rows_80[("cedar", "c2")].status, "exclude")  # whole band below 80
    def test_stale_fingerprint_reading_cannot_diagnose_live_vector(self):
        rows = self.diagnose()
        cedar = rows[("cedar", "c2")]
        # only the c2 base reading is evidence; the c0 left reading is stale
        self.assertEqual(cedar.evidence[0]["round"], "base")
        self.assertEqual(len(cedar.evidence), 1)
        self.assertEqual(cedar.source, "base")

    def test_overlapping_rounds_sharpen_the_band_into_a_verdict(self):
        # birch: base code 7 -> [70,79], left code 6 -> [65,74]; intersection [70,74]
        rows = self.diagnose()
        birch = rows[("birch", "b2")]
        self.assertEqual((birch.score_low, birch.score_high), (70, 74))
        self.assertEqual(birch.status, "exclude")
        self.assertEqual(birch.source, "base,left")
        # amber/dune/oak: base code 7 [70,79] intersected with left code 7 [75,84]
        # sharpens to [75,79], which clears the inclusive floor 75
        for item in ("amber", "dune", "oak"):
            verdict = rows[(item, item[0] + "2")]
            self.assertEqual((verdict.score_low, verdict.score_high), (75, 79))
            self.assertEqual(verdict.status, "admit")
            self.assertEqual(verdict.source, "base,left")

    def test_contradictory_readings_force_review(self):
        # ingest a second round for cedar/c2 whose band cannot overlap base [70,79]
        other = {"round": "probe78", "width": 10, "shift": -8, "max_code": 7}
        self.gateway.register_round(other)
        self.gateway.ingest([["micro-b", "q-route", "cedar", "c2", "probe78", 4]])  # band [48,57]
        cedar = self.diagnose()[("cedar", "c2")]
        self.assertEqual(cedar.status, "review")
        self.assertIsNone(cedar.score_low)
        self.assertEqual(cedar.source, "conflicting")

    def test_missing_fingerprint_stays_review_with_empty_band(self):
        raw = compact()
        raw["name"] = "uncaptured"
        self.gateway.stage(raw)
        diagnosis = self.gateway.qualification.diagnose("uncaptured", "q-easy", 60)
        for row in diagnosis:
            self.assertEqual(row.status, "review")
            self.assertIsNone(row.score_low)
            self.assertEqual(row.source, "missing")

    def test_batched_shuffled_and_replayed_ingest_keeps_diagnosis_stable(self):
        readings = list(reversed(fixture()["readings"]))
        self.gateway.ingest(readings)  # all replayed
        before = [row.record() for row in self.gateway.qualification.diagnose("micro-b", "q-route", 75)]
        chunks = [readings[:4], readings[4:9], readings[9:]]
        for chunk in chunks:
            self.gateway.ingest(list(reversed(chunk)))
        after = [row.record() for row in self.gateway.qualification.diagnose("micro-b", "q-route", 75)]
        self.assertEqual(before, after)

    def test_range_diagnosis_is_compact_only_and_keeps_live_preview_working(self):
        with self.assertRaisesRegex(ValueError, "compact"):
            self.gateway.qualification.diagnose("native-a", "q-route", 75)
        # original point-estimate report remains available for the live index
        report = self.gateway.qualification.evaluate(View("micro-b", "q-route", 75))
        self.assertEqual(len(report.items), 5)
