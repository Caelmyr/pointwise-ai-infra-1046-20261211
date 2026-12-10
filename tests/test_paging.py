import sqlite3
import unittest

from roundkey.paging.contracts import MAX_AGE, Scope
from roundkey.paging.service import Paging


class TestPaging(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        self.time = 500
        self.paging = Paging(db, lambda: self.time)
        self.scope = Scope("semantic", "q-route")
        self.rows = [{"item": str(value)} for value in range(7)]

    def test_partial_tail_produces_no_empty_extra_page(self):
        page = self.paging.first(self.scope, 3, self.rows)
        self.assertEqual(page["items"], self.rows[:3])
        position = self.paging.resolve(self.scope, page["cursor"])
        page = self.paging.continue_page(position, self.rows)
        self.assertEqual(page["items"], self.rows[3:6])
        tail = self.paging.resolve(self.scope, page["cursor"])
        page = self.paging.continue_page(tail, self.rows)
        self.assertEqual(page["items"], self.rows[6:])
        self.assertIsNone(page["cursor"])

    def test_reopening_position_reuses_next_cursor(self):
        start = self.paging.first(self.scope, 2, self.rows)["cursor"]
        pos = self.paging.resolve(self.scope, start)
        before = self.paging.continue_page(pos, self.rows)
        after = self.paging.continue_page(pos, self.rows)
        self.assertEqual(before, after)
        report = self.paging.overview(self.scope)
        self.assertEqual(report["sessions"][0]["issued_positions"], 2)
        self.assertEqual(report["sessions"][0]["furthest_offset"], 4)

    def test_cursor_is_bound_to_tenant_and_query(self):
        start = self.paging.first(self.scope, 2, self.rows)["cursor"]
        other = Scope("other", "q-route")
        for scope in (other, Scope("semantic", "q-easy")):
            with self.subTest(scope=scope), self.assertRaisesRegex(LookupError, "not active"):
                self.paging.resolve(scope, start)
        self.assertEqual(self.paging.open_count(self.scope), 1)
        self.assertEqual(self.paging.open_count(other), 0)

    def test_expired_sessions_are_rejected_and_evicted(self):
        first = self.paging.first(self.scope, 1, self.rows)
        self.assertEqual(first["expires"], 500 + MAX_AGE)
        self.time += MAX_AGE
        with self.assertRaisesRegex(LookupError, "not active"):
            self.paging.resolve(self.scope, first["cursor"])
        self.assertEqual(self.paging.maintenance(), 1)
        self.assertEqual(self.paging.maintenance(), 0)
        self.assertEqual(self.paging.overview(self.scope)["open"], 0)

    def test_short_queries_do_not_allocate_cursor_storage(self):
        result = self.paging.first(self.scope, 9, self.rows)
        self.assertEqual(result["items"], self.rows)
        self.assertIsNone(result["expires"])
        self.assertEqual(self.paging.open_count(self.scope), 0)
        with self.assertRaises(ValueError):
            self.paging.first(self.scope, 0, self.rows)

    def test_close_invalidates_all_positions(self):
        start = self.paging.first(self.scope, 1, self.rows)["cursor"]
        pos = self.paging.resolve(self.scope, start)
        second = self.paging.continue_page(pos, self.rows)["cursor"]
        self.assertTrue(self.paging.close(self.scope, start))
        with self.assertRaisesRegex(LookupError, "unknown cursor"):
            self.paging.resolve(self.scope, second)

    def test_close_query_cannot_disrupt_other_query(self):
        self.paging.first(self.scope, 1, self.rows)
        self.paging.first(self.scope, 2, self.rows)
        other = Scope("semantic", "q-easy")
        token = self.paging.first(other, 1, self.rows)["cursor"]
        self.assertEqual(self.paging.close_query(self.scope)["closed"], 2)
        self.assertEqual(self.paging.resolve(other, token).offset, 1)

    def test_cursor_syntax_is_distinct_from_missing_cursor(self):
        with self.assertRaisesRegex(ValueError, "malformed"):
            self.paging.resolve(self.scope, "not-a-cursor")
        with self.assertRaisesRegex(LookupError, "unknown"):
            self.paging.resolve(self.scope, "a" * 32)
        with self.assertRaises(ValueError):
            self.paging.resolve(self.scope, "A" * 32)
        self.assertEqual(self.paging.open_count(self.scope), 0)
        self.assertEqual(self.paging.maintenance(), 0)
