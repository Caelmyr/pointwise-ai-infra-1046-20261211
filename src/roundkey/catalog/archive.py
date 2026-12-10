from hashlib import sha256
import json
from sqlite3 import Connection

from .contracts import Release


DDL = """
CREATE TABLE IF NOT EXISTS index_release (
    name TEXT PRIMARY KEY,
    mode TEXT NOT NULL CHECK(mode IN ('exact','compact')),
    blocks INTEGER NOT NULL CHECK(blocks > 0),
    checksum TEXT NOT NULL,
    body BLOB NOT NULL
) WITHOUT ROWID
"""


def canonical(release: Release) -> bytes:
    return json.dumps(release.record(), separators=(",", ":"), sort_keys=True).encode("utf-8")


class Archive:
    def __init__(self, db: Connection):
        self.db = db
        db.execute(DDL)

    def append(self, release: Release) -> bool:
        body = canonical(release)
        checksum = sha256(body).hexdigest()
        inserted = self.db.execute(
            "INSERT OR IGNORE INTO index_release VALUES(?, ?, ?, ?, ?)",
            (release.name, release.mode, release.blocks, checksum, body),
        ).rowcount
        if not inserted and self.summary(release.name)["checksum"] != checksum:
            raise ValueError(f"immutable release differs: {release.name}")
        return bool(inserted)

    def summary(self, name: str) -> dict:
        row = self.db.execute(
            "SELECT name, mode, blocks, checksum FROM index_release WHERE name=?", (name,)
        ).fetchone()
        if row is None:
            raise LookupError(f"unknown release: {name}")
        return dict(zip(("name", "mode", "blocks", "checksum"), row))

    def load(self, name: str) -> Release:
        found = self.db.execute("SELECT checksum, body FROM index_release WHERE name=?", (name,)).fetchone()
        if found is None:
            raise LookupError(f"unknown release: {name}")
        checksum, raw = found
        if sha256(raw).hexdigest() != checksum:
            raise RuntimeError(f"release archive checksum mismatch: {name}")
        return Release.read(json.loads(raw))

    def releases(self) -> list[dict]:
        keys = ("name", "mode", "blocks", "checksum")
        return [dict(zip(keys, record)) for record in self.db.execute(
            "SELECT name, mode, blocks, checksum FROM index_release ORDER BY name"
        )]
