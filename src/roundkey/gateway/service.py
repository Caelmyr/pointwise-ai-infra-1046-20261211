from pathlib import Path

from ..catalog.service import Catalog
from ..codebook.service import Codebooks
from ..paging.contracts import Scope
from ..paging.service import Paging
from ..qualification.contracts import View
from ..qualification.service import Qualification
from ..residency.service import Residency
from ..telemetry.service import Telemetry
from ..sweep.service import Sweeps
from .contracts import Bootstrap, Search
from .database import Database


class Gateway:
    def __init__(self, location: str = ":memory:"):
        self.db = Database(location)
        connection = self.db.connection
        self.books = Codebooks(connection)
        self.catalog = Catalog(connection)
        self.telemetry = Telemetry(connection, self.books, self.catalog)
        self.qualification = Qualification(self.catalog, self.books, self.telemetry)
        self.residency = Residency(connection)
        self.paging = Paging(connection)
        self.sweeps = Sweeps(connection, self.catalog, self.books, self.telemetry, self.qualification)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.db.close()

    def load(self, filename: Path) -> dict:
        fixture = Bootstrap.read(filename)
        with self.db.atomic():
            self.residency.configure(fixture.pool)
            for release in fixture.releases:
                self.catalog.stage(release)
            for book in fixture.books:
                self.books.register(book)
            result = self.telemetry.ingest(fixture.readings)
            try:
                slot = self.residency.active(fixture.tenant)
            except LookupError:
                release = self.catalog.load(fixture.initial)
                slot = self.residency.activate(fixture.tenant, release.name, release.blocks, fixture.floor)
            return {"readings": result.record(), "active": slot.record(), "pool": self.residency.pool().record()}

    def preview(self, tenant: str, release: str, query: str) -> dict:
        with self.db.atomic(write=False):
            return self.qualification.evaluate(View(release, query, self.residency.active(tenant).floor)).record()

    def stage(self, payload: dict) -> dict:
        with self.db.atomic():
            return self.catalog.stage(payload)

    def ingest(self, readings: list) -> dict:
        if not isinstance(readings, list):
            raise ValueError("readings must be an array")
        with self.db.atomic():
            return self.telemetry.ingest(readings).record()

    def activate(self, tenant: str, release: str) -> dict:
        with self.db.atomic():
            active = self.residency.active(tenant)
            candidate = self.catalog.load(release)
            return self.residency.activate(tenant, candidate.name, candidate.blocks, active.floor).record()

    def set_floor(self, tenant: str, floor: int) -> dict:
        with self.db.atomic():
            return self.residency.threshold(tenant, floor).record()

    def reserve(self, tenant: str, blocks: int) -> dict:
        with self.db.atomic():
            return self.residency.reserve(tenant, blocks)

    def status(self, tenant: str) -> dict:
        with self.db.atomic(write=False):
            return {"active": self.residency.active(tenant).record(), "pool": self.residency.pool().record()}

    def _live(self, scope: Scope) -> tuple[dict, list[dict]]:
        slot = self.residency.active(scope.tenant)
        report = self.qualification.evaluate(View(slot.release, scope.query, slot.floor))
        return slot.record(), [row.record() for row in report.admitted()]

    def search(self, tenant: str, query: str, size: int = 20) -> dict:
        request = Search.request(tenant, query, size)
        with self.db.atomic():
            slot, items = self._live(request.scope)
            self.paging.maintenance()
            page = self.paging.first(request.scope, request.size, items)
            return dict(page, view=slot, query=query)

    def resume(self, tenant: str, query: str, cursor: str) -> dict:
        scope = Scope(tenant, query)
        with self.db.atomic():
            position = self.paging.resolve(scope, cursor)
            slot, items = self._live(scope)
            page = self.paging.continue_page(position, items)
            return dict(page, view=slot, query=query)

    def close_cursor(self, tenant: str, query: str, cursor: str) -> dict:
        with self.db.atomic():
            return {"closed": self.paging.close(Scope(tenant, query), cursor)}

    def register_round(self, payload: dict) -> dict:
        with self.db.atomic():
            return {"registered": self.books.register(payload)}

    def verify_rounds(self, captures: dict[str, list[dict]]) -> dict:
        with self.db.atomic(write=False):
            return self.books.compare_captures(captures)

    def coverage(self, release: str) -> dict:
        with self.db.atomic(write=False):
            return self.telemetry.coverage(release)

    def audit(self, tenant: str, release: str) -> dict:
        with self.db.atomic(write=False):
            active = self.residency.active(tenant)
            return self.qualification.audit_release(active.release, release, active.floor)

    def sessions(self, tenant: str, query: str) -> dict:
        with self.db.atomic(write=False):
            return self.paging.overview(Scope(tenant, query))

    def inventory(self) -> dict:
        with self.db.atomic(write=False):
            return self.residency.inventory()

    def sweep_setup(self, payload: dict) -> dict:
        with self.db.atomic():
            return self.sweeps.configure(payload)

    def sweep_program(self, device: str, window: str, profile: str) -> dict:
        with self.db.atomic():
            return self.sweeps.program(device, window, profile)

    def sweep_capture(self, device: str, window: str, target: str, native_score: int) -> dict:
        with self.db.atomic():
            return self.sweeps.capture(device, window, target, native_score)

    def sweep_preview(self, device: str) -> dict:
        with self.db.atomic(write=False):
            return self.sweeps.preview(device)

    def sweep_recommend(self, device: str, window: str) -> dict:
        with self.db.atomic(write=False):
            return self.sweeps.recommend(device, window)

    def sweep_status(self, device: str, window: str) -> dict:
        with self.db.atomic(write=False):
            return self.sweeps.status(device, window)

    def sweep_finish(self, device: str, window: str) -> dict:
        with self.db.atomic():
            return self.sweeps.finish(device, window)

    def sweep_deliver(self, device: str, window: str) -> dict:
        with self.db.atomic():
            return self.sweeps.deliver(device, window)

    def sweep_export(self, device: str, window: str) -> dict:
        with self.db.atomic(write=False):
            return self.sweeps.export(device, window)
