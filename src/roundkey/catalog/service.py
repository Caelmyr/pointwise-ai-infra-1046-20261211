from sqlite3 import Connection

from ..codebook.contracts import label
from .archive import Archive
from .contracts import Candidate, Release


class Catalog:
    def __init__(self, db: Connection):
        self.archive = Archive(db)

    def stage(self, raw: dict) -> dict:
        release = Release.read(raw)
        added = self.archive.append(release)
        return dict(self.archive.summary(release.name), staged=added)

    def load(self, name: str) -> Release:
        return self.archive.load(label(name, "release"))

    def candidates(self, name: str, query: str) -> tuple[Candidate, ...]:
        release = self.load(name)
        key = label(query, "query")
        if key not in release.queries:
            raise LookupError(f"query {key} absent from {release.name}")
        return release.queries[key]

    def describe(self, name: str) -> dict:
        release = self.load(name)
        lengths = {query: len(rows) for query, rows in release.queries.items()}
        return dict(self.archive.summary(release.name), queries=lengths)

    def list_releases(self) -> list[dict]:
        return self.archive.releases()

    def compare(self, original: str, update: str) -> dict:
        left, right = self.load(original), self.load(update)
        report = {}
        for query in sorted(left.queries.keys() | right.queries.keys()):
            old = {row.item: row.vector for row in left.queries.get(query, ())}
            new = {row.item: row.vector for row in right.queries.get(query, ())}
            report[query] = {"added": sorted(new.keys() - old.keys()),
                             "removed": sorted(old.keys() - new.keys()),
                             "changed": sorted(item for item in old.keys() & new.keys() if old[item] != new[item])}
        return {"from": left.name, "to": right.name, "queries": report}

    def export_query(self, name: str, query: str) -> dict:
        release = self.load(name)
        candidates = release.queries.get(label(query, "query"))
        if candidates is None:
            raise LookupError(f"query {query} absent from {release.name}")
        return {"release": name, "mode": release.mode, "query": query,
                "candidates": [candidate.record() for candidate in candidates]}
