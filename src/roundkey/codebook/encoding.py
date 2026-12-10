from collections.abc import Iterable
from sqlite3 import Connection

from .contracts import CheckSample, Round, SCORE_MAX, SCORE_MIN, score


SCHEMA = """
CREATE TABLE IF NOT EXISTS score_round (
    name TEXT PRIMARY KEY,
    width INTEGER NOT NULL,
    shift INTEGER NOT NULL,
    max_code INTEGER NOT NULL
) WITHOUT ROWID
"""


def encode(book: Round, native_score: int) -> int:
    raw = (score(native_score) + book.shift) // book.width
    return min(book.max_code, max(0, raw))


def bounds(book: Round, code: int) -> tuple[int, int]:
    """Inverse of ``encode``: every native score in [low, high] maps to ``code``.

    The quantizer only stores the code, so the original integer score is a range.
    Endpoint codes are clipped to the valid score domain [0, 100].
    """
    code = book.accepts(code)
    low = max(SCORE_MIN, code * book.width - book.shift)
    high = min(SCORE_MAX, (code + 1) * book.width - book.shift - 1)
    return low, high


def nominal(book: Round, code: int) -> int:
    low, _ = bounds(book, code)
    return min(SCORE_MAX, max(SCORE_MIN, low))


class RoundTable:
    def __init__(self, db: Connection):
        self.db = db
        db.execute(SCHEMA)

    def fetch(self, name: str) -> Round:
        row = self.db.execute(
            "SELECT name, width, shift, max_code FROM score_round WHERE name=?", (name,)
        ).fetchone()
        if row is None:
            raise LookupError(f"unknown round: {name}")
        return Round(*row)

    def register(self, book: Round) -> bool:
        inserted = self.db.execute(
            "INSERT OR IGNORE INTO score_round VALUES (?, ?, ?, ?)",
            (book.name, book.width, book.shift, book.max_code),
        ).rowcount
        if not inserted and self.fetch(book.name) != book:
            raise ValueError(f"round already registered with other parameters: {book.name}")
        return bool(inserted)

    def rows(self) -> Iterable[Round]:
        for row in self.db.execute("SELECT name, width, shift, max_code FROM score_round ORDER BY name"):
            yield Round(*row)


def probe(book: Round, samples: Iterable[CheckSample]) -> dict:
    count = 0
    failures = []
    for sample in samples:
        expected = encode(book, sample.native)
        if expected != sample.observed:
            failures.append({"line": count + 1, "native": sample.native,
                             "observed": sample.observed, "expected": expected})
        count += 1
    return {"round": book.name, "checked": count, "matched": count - len(failures),
            "failures": failures}
