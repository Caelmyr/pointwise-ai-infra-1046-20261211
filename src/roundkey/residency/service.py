from dataclasses import replace
from sqlite3 import Connection

from ..codebook.contracts import label, score
from .contracts import Pool, Slot, block_count
from .slots import Slots


class Residency:
    """Pool operations share the gateway's write transaction."""

    def __init__(self, db: Connection):
        self.slots = Slots(db)

    def configure(self, limit: int) -> Pool:
        block_count(limit)
        try:
            old = self.pool()
        except LookupError:
            old = Pool(limit, 0, 0)
        if limit < old.index_blocks + old.reserved_blocks:
            raise ValueError("pool shrink would displace a tenant")
        self.slots.set_limit(limit)
        return self.pool()

    def pool(self) -> Pool:
        return self.slots.pool()

    def active(self, tenant: str) -> Slot:
        slot = self.slots.get(label(tenant, "tenant"))
        if slot is None:
            raise LookupError(f"tenant has no resident index: {tenant}")
        return slot

    def activate(self, tenant: str, release: str, blocks: int, floor: int) -> Slot:
        existing = self.slots.get(label(tenant, "tenant"))
        capacity = self.pool().available + (existing.blocks if existing else 0)
        if blocks > capacity:
            raise ValueError("release exceeds resident capacity")
        if self.slots.reservation(tenant) is not None:
            raise ValueError("tenant already has a reservation")
        if existing and (existing.release, existing.floor) == (release, floor):
            return existing
        slot = Slot(tenant, release, floor, blocks, 1 if existing is None else existing.revision + 1)
        self.slots.write(slot)
        return slot

    def threshold(self, tenant: str, floor: int) -> Slot:
        old = self.active(tenant)
        if old.floor == score(floor):
            return old
        current = replace(old, floor=floor, revision=old.revision + 1)
        self.slots.write(current)
        return current

    def reserve(self, tenant: str, blocks: int) -> dict:
        label(tenant, "tenant")
        block_count(blocks)
        if self.slots.get(tenant) is not None:
            raise ValueError("tenant already has an index")
        available = self.pool().available + (self.slots.reservation(tenant) or 0)
        if blocks <= available:
            self.slots.reserve(tenant, blocks)
        return {"tenant": tenant, "blocks": blocks, "reserved": blocks <= available,
                "pool": self.pool().record()}

    def unreserve(self, tenant: str) -> dict:
        return {"released": self.slots.release(label(tenant, "tenant")), "pool": self.pool().record()}

    def inventory(self) -> dict:
        return {"capacity": self.pool().record(),
                "active": [slot.record() for slot in self.slots.active_slots()],
                "reservations": self.slots.reservations()}

    def capacity_for(self, tenant: str) -> dict:
        existing = self.slots.get(label(tenant, "tenant"))
        capacity = self.pool()
        return {"available": capacity.available,
                "current_blocks": existing.blocks if existing else 0,
                "reserved_blocks": self.slots.reservation(tenant) or 0}
