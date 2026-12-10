from collections import Counter
from collections.abc import Iterable
from sqlite3 import Connection

from ..catalog.service import Catalog
from ..codebook.contracts import label
from ..codebook.service import Codebooks
from .contracts import Intake, Reading
from .journal import Journal


class Telemetry:
    def __init__(self, db: Connection, codebooks: Codebooks, catalog: Catalog):
        self.journal = Journal(db)
        self.codebooks = codebooks
        self.catalog = catalog

    def ingest(self, raw: Iterable) -> Intake:
        releases = {}
        known_items = {}
        books = {}
        rows = []
        for value in raw:
            row = Reading.read(value)
            if row.release not in releases:
                releases[row.release] = self.catalog.load(row.release)
            release = releases[row.release]
            coordinate = (row.release, row.query)
            if coordinate not in known_items:
                known_items[coordinate] = {candidate.item for candidate in release.queries.get(row.query, ())}
            if release.mode != "compact" or row.item not in known_items[coordinate]:
                raise ValueError(f"no compact candidate for reading: {coordinate}, {row.item}")
            if row.round_name not in books:
                books[row.round_name] = self.codebooks.get(row.round_name)
            books[row.round_name].accepts(row.code)
            rows.append(row)
        return self.journal.append(rows)

    def rows(self, release: str, query: str) -> tuple[Reading, ...]:
        return self.journal.read(label(release, "release"), label(query, "query"))

    def describe(self, release: str, query: str) -> dict:
        candidates = {row.item: row.vector for row in self.catalog.candidates(release, query)}
        found = self.rows(release, query)
        round_counts = Counter(row.round_name for row in found)
        stale = sum(candidates.get(row.item) != row.vector for row in found)
        return {"release": release, "query": query, "rounds": dict(round_counts), "stale": stale,
                "rows": [row.record() for row in found]}

    def release_counts(self, release: str) -> dict:
        return {"release": self.catalog.load(release).name, "stored": self.journal.round_counts(release)}

    def coverage(self, release: str) -> dict:
        staged = self.catalog.load(release)
        populated = set(self.journal.queries(release))
        report = {}
        for query, candidates in staged.queries.items():
            readings = self.rows(release, query) if query in populated else ()
            current = {(row.item, row.vector) for row in candidates}
            seen = {(row.item, row.vector) for row in readings}
            report[query] = {"with_capture": len(current & seen), "stale_vectors": len(seen - current),
                             "no_capture": sorted(item for item, vector in current - seen)}
        return {"release": staged.name, "queries": report}
