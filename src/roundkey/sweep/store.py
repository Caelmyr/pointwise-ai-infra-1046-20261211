import json
from sqlite3 import Connection

from .contracts import DeviceSetup, Run


SCHEMA = (
    "CREATE TABLE IF NOT EXISTS sweep_device (name TEXT PRIMARY KEY, setup TEXT NOT NULL, live_profile TEXT)",
    """CREATE TABLE IF NOT EXISTS sweep_run (
        device TEXT NOT NULL REFERENCES sweep_device(name), window TEXT NOT NULL,
        profile TEXT NOT NULL, closed INTEGER NOT NULL, PRIMARY KEY(device, window)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS sweep_return (
        device TEXT NOT NULL, window TEXT NOT NULL, target TEXT NOT NULL, code INTEGER NOT NULL,
        PRIMARY KEY(device, window, target), FOREIGN KEY(device, window) REFERENCES sweep_run(device, window)
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS sweep_export (
        device TEXT NOT NULL, window TEXT NOT NULL, body TEXT NOT NULL,
        PRIMARY KEY(device, window), FOREIGN KEY(device, window) REFERENCES sweep_run(device, window)
    ) WITHOUT ROWID""",
)


class SweepStore:
    def __init__(self, db: Connection):
        self.db = db
        for store in SCHEMA:
            db.execute(store)

    def configure(self, setup: DeviceSetup) -> bool:
        content = json.dumps(setup.record(), sort_keys=True)
        inserted = self.db.execute("INSERT OR IGNORE INTO sweep_device(name, setup) VALUES (?, ?)",
                                   (setup.device, content)).rowcount
        if not inserted and self.setup(setup.device) != setup:
            raise ValueError("device sweep setup is immutable")
        return bool(inserted)

    def setup(self, device: str) -> DeviceSetup:
        row = self.db.execute("SELECT setup FROM sweep_device WHERE name=?", (device,)).fetchone()
        if row is None:
            raise LookupError(f"unknown sweep device: {device}")
        return DeviceSetup.read(json.loads(row[0]))

    def register(self, device: str) -> str | None:
        row = self.db.execute("SELECT live_profile FROM sweep_device WHERE name=?", (device,)).fetchone()
        return row[0] if row else None

    def run(self, device: str, window: str) -> Run | None:
        row = self.db.execute("SELECT profile, closed FROM sweep_run WHERE device=? AND window=?",
                              (device, window)).fetchone()
        return Run(device, window, row[0], bool(row[1])) if row else None

    def runs(self, device: str) -> tuple[Run, ...]:
        rows = self.db.execute(
            "SELECT window, profile, closed FROM sweep_run WHERE device=? ORDER BY window", (device,)
        )
        return tuple(Run(device, window, profile, bool(closed)) for window, profile, closed in rows)

    def program(self, device: str, window: str, profile: str) -> Run:
        self.db.execute("INSERT INTO sweep_run VALUES (?, ?, ?, 0)", (device, window, profile))
        self.db.execute("UPDATE sweep_device SET live_profile=? WHERE name=?", (profile, device))
        return Run(device, window, profile, False)

    def returns(self, run: Run) -> dict[str, int]:
        rows = self.db.execute("SELECT target, code FROM sweep_return WHERE device=? AND window=? ORDER BY target",
                               (run.device, run.window))
        return dict(rows)

    def capture(self, run: Run, target: str, code: int) -> bool:
        inserted = self.db.execute("INSERT OR IGNORE INTO sweep_return VALUES (?, ?, ?, ?)",
                                   (run.device, run.window, target, code)).rowcount
        if not inserted and self.returns(run)[target] != code:
            raise ValueError("different code already received for this target")
        return bool(inserted)

    def close(self, run: Run) -> None:
        self.db.execute("UPDATE sweep_run SET closed=1 WHERE device=? AND window=?", (run.device, run.window))

    def export(self, run: Run, payload: dict) -> None:
        self.db.execute("INSERT OR IGNORE INTO sweep_export VALUES (?, ?, ?)",
                        (run.device, run.window, json.dumps(payload, sort_keys=True)))

    def exported(self, run: Run) -> dict | None:
        row = self.db.execute("SELECT body FROM sweep_export WHERE device=? AND window=?",
                              (run.device, run.window)).fetchone()
        return json.loads(row[0]) if row else None
