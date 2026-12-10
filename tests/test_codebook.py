import sqlite3
import unittest

from roundkey.codebook.contracts import Round
from roundkey.codebook.service import Codebooks


BASE = {"round": "base", "width": 10, "shift": 0, "max_code": 7}
LEFT = {"round": "left", "width": 10, "shift": -5, "max_code": 7}


class TestCodebook(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        self.books = Codebooks(db)
        self.books.register(BASE)
        self.books.register(LEFT)

    def test_saturation_at_both_ends(self):
        self.assertEqual(self.books.encode("left", 0), 0)
        self.assertEqual(self.books.encode("left", 4), 0)
        self.assertEqual(self.books.encode("left", 75), 7)
        self.assertEqual(self.books.encode("left", 100), 7)

    def test_different_rounds_same_score(self):
        self.assertEqual(self.books.encode("base", 74), 7)
        self.assertEqual(self.books.encode("left", 74), 6)
        self.assertEqual(self.books.encode("left", 75), 7)

    def test_invalid_width_and_grid(self):
        for width in (0, -1, False, 101):
            with self.subTest(width=width), self.assertRaises(ValueError):
                self.books.register(dict(BASE, round="invalid", width=width))
        for native in (True, -1, 101, 30.0):
            with self.subTest(native=native), self.assertRaises(ValueError):
                self.books.encode("base", native)

    def test_registry_preserves_round_contract(self):
        self.assertFalse(self.books.register(BASE))
        with self.assertRaisesRegex(ValueError, "already registered"):
            self.books.register(dict(BASE, width=9))
        self.assertEqual(self.books.get("base"), Round.from_record(BASE))
        self.assertEqual(self.books.registered(), [BASE, LEFT])

    def test_histogram_uses_edges_of_requested_range(self):
        stats = self.books.describe_range("left", 71, 77)
        self.assertEqual(stats["count"], 7)
        self.assertEqual(stats["limits"], [0, 100])
        self.assertEqual(stats["histogram"], {6: 4, 7: 3})
        with self.assertRaises(ValueError):
            self.books.describe_range("left", 45, 44)

    def test_nominal_accepts_only_declared_valid_codes(self):
        self.assertEqual(self.books.estimate("base", 2), 20)
        self.assertEqual(self.books.estimate("left", 2), 25)
        with self.assertRaises(ValueError):
            self.books.estimate("left", 8)
        with self.assertRaises(LookupError):
            self.books.estimate("missing", 2)

    def test_decode_returns_full_native_band_and_saturates_endpoints(self):
        self.assertEqual(self.books.decode("base", 7),
                         {"round": "base", "code": 7, "score_low": 70, "score_high": 79})
        self.assertEqual(self.books.decode("left", 7),
                         {"round": "left", "code": 7, "score_low": 75, "score_high": 84})
        self.assertEqual(self.books.decode("left", 6),
                         {"round": "left", "code": 6, "score_low": 65, "score_high": 74})
        self.assertEqual(self.books.decode("base", 0),
                         {"round": "base", "code": 0, "score_low": 0, "score_high": 9})
        probe78 = {"round": "probe78", "width": 10, "shift": -8, "max_code": 7}
        self.books.register(probe78)
        self.assertEqual(self.books.decode("probe78", 6),
                         {"round": "probe78", "code": 6, "score_low": 68, "score_high": 77})
        # every score inside the band re-encodes to the same code
        for score in range(68, 78):
            self.assertEqual(self.books.encode("probe78", score), 6)
        with self.assertRaises(ValueError):
            self.books.decode("left", 8)

    def test_capture_reports_every_mismatch(self):
        report = self.books.compare_captures({
            "left": [{"native": 74, "observed": 7}, {"native": 75, "observed": 7}],
            "base": [{"native": 74, "observed": 7}],
        })
        self.assertEqual(report["mismatches"], 1)
        self.assertEqual(report["results"][0]["matched"], 1)
        self.assertEqual(report["results"][1]["failures"], [
            {"line": 1, "native": 74, "observed": 7, "expected": 6},
        ])
        with self.assertRaises(ValueError):
            self.books.check_capture("left", [])
