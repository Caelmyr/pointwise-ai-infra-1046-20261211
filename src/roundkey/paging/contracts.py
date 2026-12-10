from dataclasses import dataclass
import re

from ..codebook.contracts import bounded, label


MAX_PAGE = 50
MAX_AGE = 3600
CURSOR_SHAPE = re.compile(r"[a-f0-9]{32}\Z")


@dataclass(frozen=True)
class Scope:
    tenant: str
    query: str

    def __post_init__(self) -> None:
        label(self.tenant, "tenant")
        label(self.query, "query")


@dataclass(frozen=True)
class Session:
    uid: str
    scope: Scope
    limit: int
    issued: int
    expires: int


@dataclass(frozen=True)
class Position:
    session: Session
    offset: int


def page_size(size: int) -> int:
    return bounded(size, 1, MAX_PAGE, "size")


def cursor_id(token: str) -> str:
    if not isinstance(token, str) or CURSOR_SHAPE.fullmatch(token) is None:
        raise ValueError("malformed cursor")
    return token


@dataclass(frozen=True)
class SessionStats:
    expires: int
    page_size: int
    issued_positions: int
    furthest_offset: int

    def record(self) -> dict:
        return {"expires": self.expires, "page_size": self.page_size,
                "issued_positions": self.issued_positions, "furthest_offset": self.furthest_offset}
