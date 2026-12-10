from dataclasses import dataclass
from collections.abc import Mapping

from ..codebook.contracts import bounded, label, score


@dataclass(frozen=True)
class Candidate:
    item: str
    vector: str
    native: int | None = None

    @classmethod
    def read(cls, row: dict, exact: bool) -> "Candidate":
        if not isinstance(row, dict):
            raise ValueError("candidate must be an object")
        expected = {"item", "vector", "score"} if exact else {"item", "vector"}
        if row.keys() != expected:
            raise ValueError("candidate fields disagree with release mode")
        item = label(row["item"], "item")
        vector = label(row["vector"], "vector")
        return cls(item, vector, score(row["score"]) if exact else None)

    def record(self) -> dict:
        data = {"item": self.item, "vector": self.vector}
        if self.native is not None:
            data["score"] = self.native
        return data


@dataclass(frozen=True)
class Release:
    name: str
    mode: str
    blocks: int
    queries: Mapping[str, tuple[Candidate, ...]]

    @classmethod
    def read(cls, raw: dict) -> "Release":
        if not isinstance(raw, dict) or raw.keys() != {"name", "mode", "blocks", "queries"}:
            raise ValueError("release requires name, mode, blocks and queries")
        mode = raw["mode"]
        if mode not in ("exact", "compact"):
            raise ValueError("release mode must be exact or compact")
        if not isinstance(raw["queries"], dict) or not raw["queries"]:
            raise ValueError("a release needs at least one query")
        queries = {}
        for key in raw["queries"]:
            label(key, "query")
        for key, candidates in sorted(raw["queries"].items()):
            if not isinstance(candidates, list):
                raise ValueError("query candidates must be a list")
            parsed = [Candidate.read(row, mode == "exact") for row in candidates]
            if len({row.item for row in parsed}) != len(parsed):
                raise ValueError(f"duplicate item in query: {key}")
            queries[key] = tuple(sorted(parsed, key=lambda row: row.item))
        return cls(label(raw["name"], "release"), mode, bounded(raw["blocks"], 1, 65535, "blocks"), queries)

    def record(self) -> dict:
        return {"name": self.name, "mode": self.mode, "blocks": self.blocks,
                "queries": {key: [row.record() for row in rows] for key, rows in self.queries.items()}}
