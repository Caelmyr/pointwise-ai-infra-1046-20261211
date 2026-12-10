from dataclasses import dataclass

from ..codebook.contracts import Round, label, score


@dataclass(frozen=True)
class Target:
    name: str
    release: str
    query: str
    item: str
    vector: str
    floor: int

    @classmethod
    def read(cls, raw: dict) -> "Target":
        required = {"label", "release", "query", "item", "vector", "floor"}
        if not isinstance(raw, dict) or raw.keys() != required:
            raise ValueError("invalid sweep target")
        keys = ("label", "release", "query", "item", "vector")
        fields = [label(raw[key], key) for key in keys]
        return cls(*fields, score(raw["floor"]))

    def record(self) -> dict:
        return {
            "label": self.name,
            "release": self.release,
            "query": self.query,
            "item": self.item,
            "vector": self.vector,
            "floor": self.floor,
        }


@dataclass(frozen=True)
class DeviceSetup:
    device: str
    windows: tuple[str, ...]
    profiles: tuple[Round, ...]
    targets: tuple[Target, ...]

    @classmethod
    def read(cls, raw: dict) -> "DeviceSetup":
        keys = {"device", "windows", "profiles", "targets"}
        if not isinstance(raw, dict) or raw.keys() != keys:
            raise ValueError("invalid sweep setup")
        for field in keys - {"device"}:
            if not isinstance(raw[field], list) or not 1 <= len(raw[field]) <= 128:
                raise ValueError(f"invalid {field} list")
        windows = tuple(sorted({label(window, "window") for window in raw["windows"]}))
        profiles = tuple(sorted((Round.from_record(row) for row in raw["profiles"]), key=lambda row: row.name))
        targets = tuple(sorted((Target.read(row) for row in raw["targets"]), key=lambda row: row.name))
        if len(windows) != len(raw["windows"]) or len({book.name for book in profiles}) != len(profiles):
            raise ValueError("duplicate window or profile")
        if len({target.name for target in targets}) != len(targets):
            raise ValueError("duplicate target label")
        keys = {(row.release, row.query, row.item, row.vector) for row in targets}
        if len(keys) != len(targets):
            raise ValueError("only one audit gate can use a target in this setup")
        return cls(label(raw["device"], "device"), windows, profiles, targets)

    def record(self) -> dict:
        return {
            "device": self.device,
            "windows": list(self.windows),
            "profiles": [book.as_record() for book in self.profiles],
            "targets": [target.record() for target in self.targets],
        }

    def target(self, name: str) -> Target:
        for target in self.targets:
            if target.name == label(name, "target"):
                return target
        raise LookupError(f"unknown sweep target: {name}")


@dataclass(frozen=True)
class Run:
    device: str
    window: str
    profile: str
    closed: bool

    def record(self) -> dict:
        return {"device": self.device, "window": self.window, "profile": self.profile, "closed": self.closed}
