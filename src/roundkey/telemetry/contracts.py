from dataclasses import dataclass
from collections.abc import Sequence

from ..codebook.contracts import bounded, label


FIELDS = ("release", "query", "item", "vector", "round", "code")


@dataclass(frozen=True, order=True)
class Reading:
    release: str
    query: str
    item: str
    vector: str
    round_name: str
    code: int

    def __post_init__(self) -> None:
        for key, value in zip(FIELDS[:-1], self.identity):
            label(value, key)
        bounded(self.code, 0, 100, "code")

    @property
    def identity(self) -> tuple[str, str, str, str, str]:
        return self.release, self.query, self.item, self.vector, self.round_name

    @classmethod
    def read(cls, row: Sequence | dict) -> "Reading":
        if isinstance(row, dict):
            if row.keys() != set(FIELDS):
                raise ValueError("invalid reading record fields")
            row = [row[key] for key in FIELDS]
        if not isinstance(row, (list, tuple)) or len(row) != len(FIELDS):
            raise ValueError("reading requires release, query, item, vector, round and code")
        return cls(*row)

    def record(self) -> dict:
        return dict(zip(FIELDS, (*self.identity, self.code)))


@dataclass(frozen=True)
class Intake:
    inserted: int
    replayed: int

    def record(self) -> dict:
        return {"inserted": self.inserted, "replayed": self.replayed}
