from sqlite3 import Connection

from ..catalog.service import Catalog
from ..codebook.contracts import SCORE_MAX, SCORE_MIN
from ..codebook.encoding import bounds
from ..codebook.service import Codebooks
from ..qualification.service import Qualification
from ..telemetry.service import Telemetry
from .contracts import DeviceSetup, Run, Target
from .store import SweepStore


# Policy order when several supported rounds resolve the same set of targets:
# the online audit sample fast-gate gets a definitive verdict first, then the
# clean-drain review backlog is cleared.
DEFAULT_PRIORITY = ("fast-gate", "clean-drain")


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
        return self.store.setup(device)

    def _run(self, device: str, window: str) -> Run:
        current = self.store.run(device, window)
        if current is None:
            raise LookupError(f"sweep window not programmed: {window}")
        return current

    def _open_window(self, device: str) -> str | None:
        for run in self.store.runs(device):
            if not run.closed:
                return run.window
        return None

    def program(self, device: str, window: str, profile: str) -> dict:
        setup = self.setup(device)
        if window not in setup.windows or profile not in {book.name for book in setup.profiles}:
            raise ValueError("window or profile is not supported by this device")
        found = self.store.run(device, window)
        if found:
            if profile != found.profile:
                raise ValueError("sweep window already programmed using another profile")
            return dict(found.record(), replayed=True)
        busy = self._open_window(device)
        if busy is not None and busy != window:
            raise ValueError(
                f"device busy: window {busy} is still open; finish and deliver it before programming {window}"
            )
        return dict(self.store.program(device, window, profile).record(), replayed=False)

    def capture(self, device: str, window: str, target: str, native_score: int) -> dict:
        run = self._run(device, window)
        if run.closed:
            raise ValueError("sweep window is already closed")
        work = self.setup(device).target(target)
        # The code must reflect the profile programmed for THIS run. The shared
        # device register may already point at another window's request, so it
        # must never re-grade a return that is still outstanding here.
        code = self.books.encode(run.profile, native_score)
        stored = self.store.capture(run, target, code)
        telemetry = [work.release, work.query, work.item, work.vector, run.profile, code]
        self.telemetry.ingest([telemetry])
        return {"window": window, "target": target, "round": run.profile, "code": code, "stored": stored}

    def _diagnosis(self, target: Target) -> dict:
        verdicts = self.qualification.diagnose(target.release, target.query, target.floor)
        candidate = next(row for row in verdicts if row.item == target.item and row.vector == target.vector)
        result = candidate.record()
        result["label"] = target.name
        result["floor"] = target.floor
        return result

    def preview(self, device: str) -> dict:
        setup = self.setup(device)
        return {"device": device, "targets": [self._diagnosis(target) for target in setup.targets]}

    def _current_band(self, target: Target) -> tuple[int, int]:
        verdict = self._diagnosis(target)
        if verdict["score_low"] is None:
            return SCORE_MIN, SCORE_MAX
        return verdict["score_low"], verdict["score_high"]

    def _resolution(self, profile_name: str, target: Target, band: tuple[int, int]) -> dict:
        """Which floor verdicts each reachable code of this round can produce."""
        book = self.books.get(profile_name)
        low, high = band
        reachable = sorted({self.books.encode(profile_name, score) for score in range(low, high + 1)})
        effects = {"admit": [], "exclude": [], "review": []}
        for code in reachable:
            code_low, code_high = bounds(book, code)
            if code_low >= target.floor:
                effects["admit"].append(code)
            elif code_high < target.floor:
                effects["exclude"].append(code)
            else:
                effects["review"].append(code)
        return {"round": profile_name, "codes": reachable, "effects": effects,
                "resolves": not effects["review"]}

    def recommend(self, device: str, window: str) -> dict:
        """Pick the single supported round this whole window will re-collect with."""
        setup = self.setup(device)
        if window not in setup.windows:
            raise ValueError("window is not supported by this device")
        run = self.store.run(device, window)
        if run is not None:
            profile = run.profile
            locked = True
        else:
            busy = self._open_window(device)
            if busy is not None:
                raise ValueError(
                    f"device busy: window {busy} is still open; finish and deliver it before programming {window}"
                )
            profile, locked = self._choose_round(setup), False
        plan = []
        for target in setup.targets:
            band = self._current_band(target)
            plan.append(dict(self._resolution(profile, target, band),
                             label=target.name, floor=target.floor, band=list(band)))
        return {"device": device, "window": window, "profile": profile, "locked": locked,
                "priority": list(DEFAULT_PRIORITY), "plan": plan}

    def _choose_round(self, setup: DeviceSetup) -> str:
        bands = {target.name: self._current_band(target) for target in setup.targets}
        options = []
        for book in setup.profiles:
            resolved = {target.name for target in setup.targets
                        if self._resolution(book.name, target, bands[target.name])["resolves"]}
            options.append((book.name, resolved))

        def rank(entry: tuple[str, set[str]]) -> tuple:
            name, resolved = entry
            return (-len(resolved),) + tuple(label not in resolved for label in DEFAULT_PRIORITY) + (name,)

        return sorted(options, key=rank)[0][0]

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
        bucket = {"admit": "positive", "exclude": "negative", "review": "deferred"}
        for item in verdicts:
            destinations[bucket[item["status"]]].append(item["label"])
        for column in destinations.values():
            column.sort()
        payload = {"device": device, "window": window, "profile": run.profile, "dispatch": destinations}
        self.store.export(run, payload)
        return payload

    def export(self, device: str, window: str) -> dict:
        run = self._run(device, window)
        result = self.store.exported(run)
        if result is None:
            raise LookupError("sweep delivery has not been exported")
        return result
