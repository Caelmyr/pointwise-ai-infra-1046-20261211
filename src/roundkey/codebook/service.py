from collections import Counter
from collections.abc import Iterable
from sqlite3 import Connection

from .contracts import CheckSample, Round, SCORE_MAX, SCORE_MIN, label, score
from .encoding import RoundTable, bounds, encode, nominal, probe


class Codebooks:
    """Registry for codec settings used by collectors and inspectors."""

    def __init__(self, db: Connection):
        self.table = RoundTable(db)

    def register(self, raw: dict) -> bool:
        return self.table.register(Round.from_record(raw))

    def get(self, round_name: str) -> Round:
        return self.table.fetch(label(round_name, "round"))

    def registered(self) -> list[dict]:
        return [book.as_record() for book in self.table.rows()]

    def encode(self, round_name: str, native_score: int) -> int:
        return encode(self.get(round_name), native_score)

    def estimate(self, round_name: str, code: int) -> int:
        return nominal(self.get(round_name), code)

    def decode(self, round_name: str, code: int) -> dict:
        """Return the full native-score range that could have produced a code."""
        book = self.get(round_name)
        low, high = bounds(book, book.accepts(code))
        return {"round": round_name, "code": code, "score_low": low, "score_high": high}

    def histogram(self, round_name: str, scores: Iterable[int]) -> dict[int, int]:
        book = self.get(round_name)
        counts = Counter(encode(book, native_score) for native_score in scores)
        return dict(sorted(counts.items()))

    def describe_range(self, round_name: str, start: int, end: int) -> dict:
        lower, upper = score(start), score(end)
        if lower > upper:
            raise ValueError("start must be at most end")
        return {
            "round": self.get(round_name).as_record(),
            "count": upper - lower + 1,
            "limits": [SCORE_MIN, SCORE_MAX],
            "histogram": self.histogram(round_name, range(lower, upper + 1)),
        }

    def check_capture(self, round_name: str, captured: list[dict]) -> dict:
        """Compare a collector's native diagnostic sweep with the registered codec."""
        if not isinstance(captured, list) or not captured:
            raise ValueError("codec capture must contain at least one row")
        book = self.get(round_name)
        samples = (CheckSample.read(row, book) for row in captured)
        return probe(book, samples)

    def compare_captures(self, captures: dict[str, list[dict]]) -> dict:
        if not isinstance(captures, dict) or not captures:
            raise ValueError("expected an object keyed by round")
        results = [self.check_capture(name, captures[name]) for name in sorted(captures)]
        return {"results": results, "mismatches": sum(len(row["failures"]) for row in results)}
