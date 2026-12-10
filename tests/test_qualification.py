from roundkey.qualification.contracts import View
from support import FixtureCase, compact, items


class TestQualification(FixtureCase):
    def test_native_includes_exact_threshold_and_zero(self):
        report = self.gateway.preview("semantic", "native-a", "q-route")
        self.assertEqual([row["item"] for row in report["items"] if row["status"] == "admit"],
                         ["amber", "cedar", "dune"])
        empty = self.gateway.qualification.evaluate(View("native-a", "q-route", 100))
        self.assertEqual(empty.record()["totals"]["admit"], 0)
        self.gateway.set_floor("semantic", 78)
        self.assertEqual(items(self.gateway.search("semantic", "q-route")), ["amber", "dune"])

    def test_clear_compact_line_at_safe_floor(self):
        self.gateway.set_floor("semantic", 60)
        report = self.gateway.preview("semantic", "micro-b", "q-easy")
        admitted = [row["item"] for row in report["items"] if row["status"] == "admit"]
        rejected = [row["item"] for row in report["items"] if row["status"] == "exclude"]
        self.assertEqual(admitted, ["amber"])
        self.assertEqual(rejected, ["birch"])

    def test_unobserved_candidate_never_qualifies(self):
        raw = compact()
        raw["name"] = "uncaptured"
        self.gateway.stage(raw)
        report = self.gateway.qualification.evaluate(View("uncaptured", "q-easy", 60))
        self.assertEqual(report.admitted(), ())
        self.assertTrue(all(row.signal is None for row in report.items))

    def test_sweep_matches_native_report_at_each_floor(self):
        q = self.gateway.qualification
        report = q.sweep("native-a", "q-route", 72, 84)
        self.assertEqual(len(report["curve"]), 13)
        for step in report["curve"]:
            expected = len(q.evaluate(View("native-a", "q-route", step["floor"])).admitted())
            self.assertEqual(step["admitted"], expected)
        with self.assertRaises(ValueError):
            q.sweep("native-a", "q-route", 84, 72)

    def test_review_report_keeps_comparison_query_scope(self):
        self.gateway.set_floor("semantic", 60)
        report = self.gateway.qualification.compare("native-a", "micro-b", "q-easy", 60)
        self.assertEqual(report["before"]["query"], "q-easy")
        self.assertEqual(report["after"]["query"], "q-easy")
        self.assertEqual([row["item"] for row in report["changes"]], ["amber", "birch"])
        self.assertEqual(report["changes"][0]["to"]["vector"], "a2")

    def test_release_audit_accounts_for_each_candidate(self):
        audit = self.gateway.audit("semantic", "micro-b")
        self.assertEqual(sum(audit["total_transitions"].values()), 7)
        self.assertEqual(sum(audit["queries"]["q-route"].values()), 5)
        self.assertEqual(sum(audit["queries"]["q-easy"].values()), 2)

    def test_empty_listing_and_missing_query_have_distinct_meaning(self):
        raw = compact()
        raw.update(name="zero", queries={"empty": []})
        self.gateway.stage(raw)
        report = self.gateway.preview("semantic", "zero", "empty")
        self.assertEqual(report["items"], [])
        self.assertEqual(sum(report["totals"].values()), 0)
        with self.assertRaisesRegex(LookupError, "absent"):
            self.gateway.preview("semantic", "zero", "missing")

    def test_release_audit_reports_queries_present_on_only_one_side(self):
        candidate = compact()
        candidate["name"] = "next-compact"
        candidate["queries"] = {"q-other": [{"item": "fern", "vector": "f2"}]}
        self.gateway.stage(candidate)
        report = self.gateway.audit("semantic", "next-compact")
        self.assertEqual(set(report["queries"]), {"q-easy", "q-route", "q-other"})
        self.assertEqual(report["queries"]["q-route"], {"admit->absent": 3, "exclude->absent": 1})
        self.assertEqual(sum(report["queries"]["q-other"].values()), 1)
        self.assertEqual(sum(report["total_transitions"].values()), 7)
