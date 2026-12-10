from collections.abc import Iterable
from sqlite3 import Connection

from .contracts import Intake, Reading


SCHEMA = """
CREATE TABLE IF NOT EXISTS round_reading (
    release TEXT NOT NULL,
    query TEXT NOT NULL,
    item TEXT NOT NULL,
    vector TEXT NOT NULL,
    round TEXT NOT NULL,
    code INTEGER NOT NULL CHECK(code >= 0),
    PRIMARY KEY(release, query, item, vector, round)
) WITHOUT ROWID
"""


class Journal:
    def __init__(self, db: Connection):
        self.db = db
        db.execute(SCHEMA)

    def append(self, batch: Iterable[Reading]) -> Intake:
        inserted = replayed = 0
        self.db.execute("SAVEPOINT append_readings")
        try:
            for row in batch:
                if self.db.execute("INSERT OR IGNORE INTO round_reading VALUES (?, ?, ?, ?, ?, ?)",
                                   (*row.identity, row.code)).rowcount:
                    inserted += 1
                    continue
                code, = self.db.execute(
                    "SELECT code FROM round_reading WHERE release=? AND query=? AND item=? AND vector=? AND round=?",
                    row.identity,
                ).fetchone()
                if code != row.code:
                    raise ValueError(f"conflicting round reading: {row.identity}")
                replayed += 1
        except BaseException:
            self.db.execute("ROLLBACK TO append_readings")
            raise
        finally:
            self.db.execute("RELEASE append_readings")
        return Intake(inserted, replayed)

    def read(self, release: str, query: str) -> tuple[Reading, ...]:
        sql = ("SELECT release, query, item, vector, round, code FROM round_reading "
               "WHERE release=? AND query=? ORDER BY item, vector, round")
        return tuple(Reading(*raw) for raw in self.db.execute(sql, (release, query)))

    def round_counts(self, release: str) -> dict[str, int]:
        sql = "SELECT round, count(*) FROM round_reading WHERE release=? GROUP BY round ORDER BY round"
        return dict(self.db.execute(sql, (release,)))

    def queries(self, release: str) -> tuple[str, ...]:
        return tuple(query for query, in self.db.execute(
            "SELECT DISTINCT query FROM round_reading WHERE release=? ORDER BY query", (release,)
        ))
