from dataclasses import dataclass
from pathlib import Path
import json

from ..codebook.contracts import bounded, label, score
from ..paging.contracts import Scope, page_size


@dataclass(frozen=True)
class Search:
    scope: Scope
    size: int = 20

    def __post_init__(self):
        page_size(self.size)

    @classmethod
    def request(cls, tenant: str, query: str, size: int = 20) -> "Search":
        return cls(Scope(tenant, query), size)


@dataclass(frozen=True)
class Bootstrap:
    tenant: str
    floor: int
    pool: int
    initial: str
    releases: list[dict]
    books: list[dict]
    readings: list[list]

    @classmethod
    def read(cls, filename: Path) -> "Bootstrap":
        payload = json.loads(filename.read_text(encoding="utf-8"))
        required = {"tenant", "floor", "pool", "releases", "books", "readings"}
        if not isinstance(payload, dict) or not required <= payload.keys():
            raise ValueError("maintenance file is missing required fields")
        if any(not isinstance(payload.get(key), list) for key in ("releases", "books", "readings")):
            raise ValueError("maintenance file requires release, codebook and reading arrays")
        releases = payload["releases"]
        if not releases or not isinstance(releases[0], dict):
            raise ValueError("maintenance file requires an initial release")
        return cls(
            label(payload["tenant"], "tenant"),
            score(payload["floor"]),
            bounded(payload["pool"], 1, 65535, "blocks"),
            label(releases[0].get("name"), "release"),
            releases,
            payload["books"],
            payload["readings"],
        )
