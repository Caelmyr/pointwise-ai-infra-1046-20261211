from ..catalog.contracts import Release
from ..catalog.service import Catalog
from ..codebook.service import Codebooks
from ..telemetry.service import Telemetry
from .contracts import Diagnosis, Report, View
from .scoring import exact_assess, item_changes, match_primary, nominal_assess, range_diagnose, transitions


class Qualification:
    def __init__(self, catalog: Catalog, books: Codebooks, telemetry: Telemetry):
        self.catalog = catalog
        self.books = books
        self.telemetry = telemetry

    def evaluate(self, view: View) -> Report:
        return self._evaluate(self.catalog.load(view.release), view)

    def diagnose(self, release: str, query: str, floor: int) -> tuple[Diagnosis, ...]:
        """Range-based compact diagnosis using all registered live-fingerprint readings."""
        staged = self.catalog.load(release)
        rows = staged.queries.get(query)
        if rows is None:
            raise LookupError(f"query {query} absent from {release}")
        if staged.mode != "compact":
            raise ValueError("range diagnosis is only defined for compact releases")
        readings = self.telemetry.rows(release, query)
        return range_diagnose(rows, readings, floor, self.books.get)

    def _evaluate(self, release: Release, view: View) -> Report:
        rows = release.queries.get(view.query)
        if rows is None:
            raise LookupError(f"query {view.query} absent from {release.name}")
        if release.mode == "exact":
            items = exact_assess(rows, view.floor)
        else:
            primary = match_primary(self.telemetry.rows(view.release, view.query))
            items = nominal_assess(rows, primary, view.floor, self.books.estimate)
        return Report(view, release.mode, items)

    def compare(self, left: str, right: str, query: str, floor: int) -> dict:
        old = self.evaluate(View(left, query, floor))
        new = self.evaluate(View(right, query, floor))
        return {"before": old.record(), "after": new.record(), "changes": item_changes(old.items, new.items)}

    def sweep(self, release: str, query: str, lower: int, upper: int) -> dict:
        start, end = View(release, query, lower), View(release, query, upper)
        if start.floor > end.floor:
            raise ValueError("lower threshold exceeds upper threshold")
        base = self.evaluate(start)
        histogram = {key: 0 for key in range(start.floor, end.floor + 1)}
        remaining = len(base.admitted())
        for row in base.admitted():
            if row.signal < end.floor:
                histogram[row.signal + 1] += 1
        curve = []
        for threshold, dropped in histogram.items():
            remaining -= dropped
            curve.append({"floor": threshold, "admitted": remaining})
        return {"release": release, "query": query, "curve": curve}

    def audit_release(self, active: str, proposed: str, floor: int) -> dict:
        old, new = self.catalog.load(active), self.catalog.load(proposed)
        report = {}
        combined = {}
        for query in sorted(old.queries.keys() | new.queries.keys()):
            left = self._evaluate(old, View(active, query, floor)).items if query in old.queries else ()
            right = self._evaluate(new, View(proposed, query, floor)).items if query in new.queries else ()
            changes = transitions(left, right)
            report[query] = changes
            for state, count in changes.items():
                combined[state] = combined.get(state, 0) + count
        return {"active": active, "proposed": proposed, "floor": floor,
                "queries": report, "total_transitions": dict(sorted(combined.items()))}
