import sqlite3
import unittest

from roundkey.residency.service import Residency


class TestResidency(unittest.TestCase):
    def setUp(self):
        db = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(db.close)
        self.residency = Residency(db)
        self.residency.configure(12)
        self.residency.activate("semantic", "native-a", 12, 75)

    def test_second_tenant_fits_only_after_switch(self):
        before = self.residency.reserve("catalog", 6)
        self.assertFalse(before["reserved"])
        self.assertEqual(before["pool"]["available"], 0)
        self.residency.activate("semantic", "micro-b", 5, 75)
        after = self.residency.reserve("catalog", 6)
        self.assertTrue(after["reserved"])
        self.assertEqual(after["pool"]["available"], 1)

    def test_existing_reservation_survives_rejected_resize(self):
        self.residency.activate("semantic", "micro-b", 5, 75)
        self.residency.reserve("catalog", 6)
        self.assertFalse(self.residency.reserve("catalog", 8)["reserved"])
        self.assertEqual(self.residency.inventory()["reservations"], {"catalog": 6})
        self.assertEqual(self.residency.capacity_for("catalog")["reserved_blocks"], 6)

    def test_floor_change_preserves_allocation(self):
        self.assertEqual(self.residency.threshold("semantic", 75).revision, 1)
        changed = self.residency.threshold("semantic", 78)
        self.assertEqual(changed.floor, 78)
        self.assertEqual(changed.release, "native-a")
        self.assertEqual(changed.blocks, 12)
        self.assertEqual(changed.revision, 2)
        self.assertEqual(self.residency.pool().available, 0)

    def test_rejected_return_does_not_displace_reservation(self):
        switched = self.residency.activate("semantic", "micro-b", 5, 75)
        self.residency.reserve("catalog", 6)
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.residency.activate("semantic", "native-a", 12, 75)
        self.assertEqual(self.residency.active("semantic"), switched)
        self.assertEqual(self.residency.pool().reserved_blocks, 6)

    def test_pool_cannot_shrink_below_used(self):
        with self.assertRaisesRegex(ValueError, "shrink"):
            self.residency.configure(11)
        self.assertEqual(self.residency.pool().limit, 12)
        self.assertEqual(self.residency.configure(13).available, 1)
        with self.assertRaisesRegex(ValueError, "blocks"):
            self.residency.reserve("catalog", 0)

    def test_unreserve_is_idempotent(self):
        self.residency.activate("semantic", "micro-b", 5, 75)
        self.residency.reserve("catalog", 6)
        self.assertTrue(self.residency.unreserve("catalog")["released"])
        repeated = self.residency.unreserve("catalog")
        self.assertFalse(repeated["released"])
        self.assertEqual(repeated["pool"]["available"], 7)

    def test_replayed_activation_and_unknown_tenant(self):
        self.assertEqual(self.residency.activate("semantic", "native-a", 12, 75).revision, 1)
        self.assertEqual(self.residency.inventory()["active"][0]["blocks"], 12)
        with self.assertRaisesRegex(LookupError, "no resident index"):
            self.residency.threshold("reader", 60)

    def test_reservation_identity_cannot_be_double_counted(self):
        self.residency.activate("semantic", "micro-b", 5, 75)
        with self.assertRaisesRegex(ValueError, "already has an index"):
            self.residency.reserve("semantic", 2)
        self.assertEqual(self.residency.pool().available, 7)
        self.residency.reserve("catalog", 6)
        with self.assertRaisesRegex(ValueError, "already has a reservation"):
            self.residency.activate("catalog", "micro-b", 1, 75)
        pool = self.residency.pool()
        self.assertEqual((pool.index_blocks, pool.reserved_blocks, pool.available), (5, 6, 1))
