from roundkey.gateway.service import Gateway

from support import FIXTURE, FixtureCase, compact, fixture


class TestCatalog(FixtureCase):
    def test_lists_releases_with_capacity(self):
        releases = self.gateway.catalog.list_releases()
        self.assertEqual([(item["name"], item["blocks"]) for item in releases], [("micro-b", 5), ("native-a", 12)])
        self.assertEqual(self.gateway.catalog.describe("micro-b")["queries"], {"q-easy": 2, "q-route": 5})

    def test_identical_replay_after_candidate_shuffle(self):
        original = self.gateway.catalog.describe("micro-b")
        raw = compact()
        raw["queries"]["q-route"].reverse()
        observed = self.gateway.stage(raw)
        self.assertFalse(observed["staged"])
        self.assertEqual(observed["checksum"], original["checksum"])

    def test_conflicting_release_is_rejected(self):
        raw = compact()
        raw["blocks"] = 4
        with self.assertRaisesRegex(ValueError, "immutable release"):
            self.gateway.stage(raw)
        self.assertEqual(self.gateway.catalog.describe("micro-b")["blocks"], 5)

    def test_identifiers_keep_leading_zeros_and_reject_duplicates(self):
        raw = compact()
        raw["name"] = "test-rel"
        raw["queries"] = {"q-num": [{"item": "001", "vector": "0009"}, {"item": "1", "vector": "9"}]}
        self.assertTrue(self.gateway.stage(raw)["staged"])
        rows = self.gateway.catalog.export_query("test-rel", "q-num")["candidates"]
        self.assertEqual([row["item"] for row in rows], ["001", "1"])
        raw["queries"]["q-num"].append(raw["queries"]["q-num"][0])
        with self.assertRaisesRegex(ValueError, "duplicate item"):
            self.gateway.stage(raw)

    def test_catalog_detects_candidate_shape_mismatch(self):
        raw = fixture()["releases"][0]
        raw["queries"]["q-easy"][0].pop("score")
        with self.assertRaisesRegex(ValueError, "release mode"):
            self.gateway.stage(raw)
        with self.assertRaises(LookupError):
            self.gateway.catalog.candidates("native-a", "q-missing")

    def test_compares_vector_changes_and_new_items(self):
        report = self.gateway.catalog.compare("native-a", "micro-b")["queries"]
        self.assertEqual(report["q-route"], {"added": ["oak"], "removed": [],
                                             "changed": ["amber", "birch", "cedar", "dune"]})
        self.assertEqual(report["q-easy"]["added"], [])

    def test_checks_archive_body_when_reopening(self):
        location = str(self.location())
        with Gateway(location) as writer:
            writer.load(FIXTURE)
            writer.db.connection.execute("UPDATE index_release SET body=? WHERE name='native-a'", (b"{}",))
        with Gateway(location) as reader, self.assertRaisesRegex(RuntimeError, "checksum mismatch"):
            reader.catalog.load("native-a")
