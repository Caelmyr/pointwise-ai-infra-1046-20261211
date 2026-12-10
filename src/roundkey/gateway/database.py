from contextlib import contextmanager
from pathlib import Path
import sqlite3


class Database:
    def __init__(self, location: str):
        if location != ":memory:":
            Path(location).parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(location, timeout=2, isolation_level=None)
        self.connection.execute("PRAGMA foreign_keys=ON")
        if location != ":memory:":
            self.connection.execute("PRAGMA journal_mode=WAL")

    @contextmanager
    def atomic(self, *, write: bool = True):
        self.connection.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        try:
            yield self.connection
            self.connection.commit()
        except BaseException:
            self.connection.rollback()
            raise

    def close(self) -> None:
        self.connection.close()
