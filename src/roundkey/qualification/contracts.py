from dataclasses import dataclass

from ..codebook.contracts import label, score


@dataclass(frozen=True)
class View:
    release: str
    query: str
    floor: int

    def __post_init__(self) -> None:
        label(self.release, "release")
        label(self.query, "query")
        score(self.floor)


@dataclass(frozen=True)
class Assessment:
    item: str
    vector: str
    status: str
    signal: int | None
    source: str

    def record(self) -> dict:
        return {"item": self.item, "vector": self.vector, "status": self.status,
                "signal": self.signal, "source": self.source}


@dataclass(frozen=True)
class Diagnosis:
    """Range-based verdict over every valid reading of a live fingerprint."""
    item: str
    vector: str
    status: str  # admit | exclude | review
    score_low: int | None
    score_high: int | None
    source: str
    evidence: tuple[dict, ...]

    def record(self) -> dict:
        return {
            "item": self.item,
            "vector": self.vector,
            "status": self.status,
            "score_low": self.score_low,
            "score_high": self.score_high,
            "source": self.source,
            "evidence": list(self.evidence),
        }


@dataclass(frozen=True)
class Report:
    view: View
    mode: str
    items: tuple[Assessment, ...]

    def admitted(self) -> tuple[Assessment, ...]:
        return tuple(row for row in self.items if row.status == "admit")

    def record(self) -> dict:
        totals = {key: 0 for key in ("admit", "exclude", "no_signal")}
        for row in self.items:
            totals[row.status] = totals.get(row.status, 0) + 1
        return {
            "release": self.view.release,
            "query": self.view.query,
            "floor": self.view.floor,
            "mode": self.mode,
            "totals": totals,
            "items": [row.record() for row in self.items],
        }
