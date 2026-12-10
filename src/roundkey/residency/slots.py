from sqlite3 import Connection

from .contracts import Pool, Slot


SCHEMAS = (
    "CREATE TABLE IF NOT EXISTS pool_limit (id INTEGER PRIMARY KEY CHECK(id=1), blocks INTEGER NOT NULL)",
    """CREATE TABLE IF NOT EXISTS resident_slot (
        tenant TEXT PRIMARY KEY, release TEXT NOT NULL, floor INTEGER NOT NULL,
        blocks INTEGER NOT NULL, revision INTEGER NOT NULL
    ) WITHOUT ROWID""",
    "CREATE TABLE IF NOT EXISTS reserved_slot (tenant TEXT PRIMARY KEY, blocks INTEGER NOT NULL) WITHOUT ROWID",
)


class Slots:
    def __init__(self, db: Connection):
        self.db = db
        for ddl in SCHEMAS:
            self.db.execute(ddl)

    def get(self, tenant: str) -> Slot | None:
        raw = self.db.execute("SELECT tenant, release, floor, blocks, revision FROM resident_slot WHERE tenant=?",
                              (tenant,)).fetchone()
        return Slot(*raw) if raw else None

    def write(self, slot: Slot) -> None:
        self.db.execute("""INSERT INTO resident_slot VALUES(?, ?, ?, ?, ?)
            ON CONFLICT(tenant) DO UPDATE SET release=excluded.release, floor=excluded.floor,
            blocks=excluded.blocks, revision=excluded.revision""",
                        (slot.tenant, slot.release, slot.floor, slot.blocks, slot.revision))

    def set_limit(self, limit: int) -> None:
        self.db.execute("INSERT INTO pool_limit VALUES(1, ?) ON CONFLICT(id) DO UPDATE SET blocks=excluded.blocks", (limit,))

    def pool(self) -> Pool:
        limit = self.db.execute("SELECT blocks FROM pool_limit WHERE id=1").fetchone()
        if limit is None:
            raise LookupError("no pool configured")
        used, reserved = self.db.execute("""SELECT
            (SELECT coalesce(sum(blocks), 0) FROM resident_slot),
            (SELECT coalesce(sum(blocks), 0) FROM reserved_slot)
        """).fetchone()
        return Pool(limit[0], used, reserved)

    def reservation(self, tenant: str) -> int | None:
        record = self.db.execute("SELECT blocks FROM reserved_slot WHERE tenant=?", (tenant,)).fetchone()
        return record[0] if record else None

    def reserve(self, tenant: str, blocks: int) -> None:
        self.db.execute("""INSERT INTO reserved_slot VALUES(?, ?)
            ON CONFLICT(tenant) DO UPDATE SET blocks=excluded.blocks""", (tenant, blocks))

    def release(self, tenant: str) -> bool:
        return bool(self.db.execute("DELETE FROM reserved_slot WHERE tenant=?", (tenant,)).rowcount)

    def active_slots(self) -> tuple[Slot, ...]:
        rows = self.db.execute("SELECT tenant, release, floor, blocks, revision FROM resident_slot ORDER BY tenant")
        return tuple(Slot(*row) for row in rows)

    def reservations(self) -> dict[str, int]:
        return dict(self.db.execute("SELECT tenant, blocks FROM reserved_slot ORDER BY tenant"))
