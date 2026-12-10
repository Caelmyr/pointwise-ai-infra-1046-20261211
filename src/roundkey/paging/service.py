from collections.abc import Callable, Sequence
from sqlite3 import Connection
from time import time

from .contracts import MAX_AGE, Position, Scope, Session, cursor_id, page_size
from .positions import Positions


class Paging:
    def __init__(self, db: Connection, now: Callable[[], float] = time):
        self.positions = Positions(db)
        self.now = now

    def _slice(self, position: Position, items: Sequence[dict]) -> dict:
        start = position.offset
        stop = min(start + position.session.limit, len(items))
        next_cursor = self.positions.at(position.session, stop) if stop < len(items) else None
        return {
            "items": list(items[start:stop]),
            "cursor": next_cursor,
            "offset": start,
            "expires": position.session.expires if next_cursor else None,
        }

    def first(self, scope: Scope, size: int, items: Sequence[dict]) -> dict:
        page_size(size)
        if len(items) <= size:
            return {"items": list(items), "cursor": None, "offset": 0, "expires": None}
        now = int(self.now())
        session = self.positions.create(scope, size, now, now + MAX_AGE)
        return self._slice(Position(session, 0), items)

    def resolve(self, scope: Scope, token: str) -> Position:
        found = self.positions.locate(cursor_id(token))
        if found.session.scope != scope or found.session.expires <= int(self.now()):
            raise LookupError("cursor is not active for this query")
        return found

    def continue_page(self, position: Position, items: Sequence[dict]) -> dict:
        return self._slice(position, items)

    def close(self, scope: Scope, token: str) -> bool:
        return self.positions.close(self.resolve(scope, token).session)

    def maintenance(self) -> int:
        return self.positions.evict(int(self.now()))

    def open_count(self, scope: Scope) -> int:
        return self.positions.count(scope, int(self.now()))

    def overview(self, scope: Scope) -> dict:
        rows = self.positions.overview(scope, int(self.now()))
        return {
            "tenant": scope.tenant,
            "query": scope.query,
            "open": len(rows),
            "sessions": [row.record() for row in rows],
        }

    def close_query(self, scope: Scope) -> dict:
        return {"tenant": scope.tenant, "query": scope.query, "closed": self.positions.close_scope(scope)}
