from sqlite3 import Connection

from ..catalog.service import Catalog
from ..codebook.contracts import label
from ..codebook.service import Codebooks
from ..qualification.contracts import View
from ..qualification.service import Qualification
from ..telemetry.service import Telemetry
from .contracts import DeviceSetup, Run
from .store import SweepStore


class Sweeps:
    def __init__(self, db: Connection, catalog: Catalog, books: Codebooks,
                 telemetry: Telemetry, qualification: Qualification):
        self.store = SweepStore(db)
        self.catalog = catalog
        self.books = books
        self.telemetry = telemetry
        self.qualification = qualification

    def configure(self, raw: dict) -> dict:
        setup = DeviceSetup.read(raw)
        for target in setup.targets:
            candidates = self.catalog.candidates(target.release, target.query)
            if not any((item.item, item.vector) == (target.item, target.vector) for item in candidates):
                raise ValueError(f"target not in live candidate manifest: {target.name}")
            if self.catalog.load(target.release).mode != "compact":
                raise ValueError("sweep targets must belong to a compact release")
        for book in setup.profiles:
            self.books.register(book.as_record())
        return {"device": setup.device, "configured": self.store.configure(setup)}

    def setup(self, device: str) -> DeviceSetup:
        return self.store.setup(label(device, "device"))

    def _run(self, device: str, window: str) -> Run:
        current = self.store.run(label(device, "device"), label(window, "window"))
        if current is None:
            raise LookupError(f"sweep window not programmed: {window}")
        return current

    def program(self, device: str, window: str, profile: str) -> dict:
        setup = self.setup(device)
        if window not in setup.windows or profile not in {book.name for book in setup.profiles}:
            raise ValueError("window or profile is not supported by this device")
        found = self.store.run(device, window)
        if found:
            if profile != found.profile:
                raise ValueError("sweep window already programmed using another profile")
            return dict(found.record(), replayed=True)
        return dict(self.store.program(device, window, profile).record(), replayed=False)

    def capture(self, device: str, window: str, target: str, native_score: int) -> dict:
        run = self._run(device, window)
        if run.closed:
            raise ValueError("sweep window is already closed")
        work = self.setup(device).target(target)
        current_profile = self.store.register(device)
        if current_profile is None:
            raise LookupError("device has no programmed profile")
        code = self.books.encode(current_profile, native_score)
        stored = self.store.capture(run, target, code)
        telemetry = [work.release, work.query, work.item, work.vector, run.profile, code]
        self.telemetry.ingest([telemetry])
        return {"window": window, "target": target, "round": run.profile, "code": code, "stored": stored}

    def preview(self, device: str) -> dict:
        setup = self.setup(device)
        verdicts = []
        for target in setup.targets:
            view = View(target.release, target.query, target.floor)
            report = self.qualification.evaluate(view)
            candidate = next(row for row in report.items if row.item == target.item and row.vector == target.vector)
            verdicts.append(dict(candidate.record(), label=target.name, floor=target.floor))
        return {"device": device, "targets": verdicts}

    def status(self, device: str, window: str) -> dict:
        run = self._run(device, window)
        received = self.store.returns(run)
        missing = sorted(target.name for target in self.setup(device).targets if target.name not in received)
        return dict(run.record(), captured=received, missing=missing, live_profile=self.store.register(device))

    def finish(self, device: str, window: str) -> dict:
        run = self._run(device, window)
        status = self.status(device, window)
        if status["missing"]:
            raise ValueError("cannot finish before all sweep targets respond")
        self.store.close(run)
        return dict(status, closed=True)

    def deliver(self, device: str, window: str) -> dict:
        run = self._run(device, window)
        if not run.closed:
            raise ValueError("finish the sweep before delivering results")
        saved = self.store.exported(run)
        if saved is not None:
            return saved
        verdicts = self.preview(device)["targets"]
        destinations = {"positive": [], "negative": [], "deferred": []}
        bucket = {"admit": "positive", "exclude": "negative"}
        for item in verdicts:
            destinations[bucket.get(item["status"], "deferred")].append(item["label"])
        payload = {"device": device, "window": window, "profile": run.profile, "dispatch": destinations}
        self.store.export(run, payload)
        return payload

    def export(self, device: str, window: str) -> dict:
        run = self._run(device, window)
        result = self.store.exported(run)
        if result is None:
            raise LookupError("sweep delivery has not been exported")
        return result
