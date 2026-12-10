from secrets import token_hex
from sqlite3 import Connection

from .contracts import Position, Scope, Session, SessionStats


DDL = (
    """CREATE TABLE IF NOT EXISTS search_session (
        uid TEXT PRIMARY KEY, tenant TEXT NOT NULL, query TEXT NOT NULL,
        page_size INTEGER NOT NULL, issued INTEGER NOT NULL, expires INTEGER NOT NULL
    ) WITHOUT ROWID""",
    """CREATE TABLE IF NOT EXISTS search_position (
        token TEXT PRIMARY KEY, uid TEXT NOT NULL REFERENCES search_session(uid) ON DELETE CASCADE,
        offset INTEGER NOT NULL CHECK (offset > 0), UNIQUE(uid, offset)
    ) WITHOUT ROWID""",
    "CREATE INDEX IF NOT EXISTS expiry ON search_session(expires)",
)


class Positions:
    def __init__(self, db: Connection):
        self.db = db
        self.db.execute("PRAGMA foreign_keys=ON")
        for statement in DDL:
            self.db.execute(statement)

    def create(self, scope: Scope, limit: int, now: int, expires: int) -> Session:
        session = Session(token_hex(16), scope, limit, now, expires)
        self.db.execute("INSERT INTO search_session VALUES(?, ?, ?, ?, ?, ?)",
                        (session.uid, scope.tenant, scope.query, limit, now, expires))
        return session

    def at(self, session: Session, offset: int) -> str:
        self.db.execute("INSERT INTO search_position VALUES(?, ?, ?) ON CONFLICT(uid, offset) DO NOTHING",
                        (token_hex(16), session.uid, offset))
        token, = self.db.execute("SELECT token FROM search_position WHERE uid=? AND offset=?",
                                 (session.uid, offset)).fetchone()
        return token

    def locate(self, token: str) -> Position:
        row = self.db.execute("""SELECT s.uid, s.tenant, s.query, s.page_size, s.issued, s.expires, p.offset
            FROM search_position p JOIN search_session s USING(uid) WHERE p.token=?""", (token,)).fetchone()
        if row is None:
            raise LookupError("unknown cursor")
        uid, tenant, query, size, issued, expires, offset = row
        return Position(Session(uid, Scope(tenant, query), size, issued, expires), offset)

    def close(self, session: Session) -> bool:
        return bool(self.db.execute("DELETE FROM search_session WHERE uid=?", (session.uid,)).rowcount)

    def evict(self, now: int) -> int:
        return self.db.execute("DELETE FROM search_session WHERE expires <= ?", (now,)).rowcount

    def count(self, scope: Scope, now: int) -> int:
        count, = self.db.execute("SELECT count(*) FROM search_session WHERE tenant=? AND query=? AND expires>?",
                                 (scope.tenant, scope.query, now)).fetchone()
        return count

    def overview(self, scope: Scope, now: int) -> tuple[SessionStats, ...]:
        rows = self.db.execute("""SELECT s.expires, s.page_size, count(p.token), coalesce(max(p.offset), 0)
            FROM search_session s LEFT JOIN search_position p USING(uid)
            WHERE s.tenant=? AND s.query=? AND s.expires>?
            GROUP BY s.uid ORDER BY s.expires, s.uid
        """, (scope.tenant, scope.query, now))
        return tuple(SessionStats(*row) for row in rows)

    def close_scope(self, scope: Scope) -> int:
        return self.db.execute("DELETE FROM search_session WHERE tenant=? AND query=?",
                               (scope.tenant, scope.query)).rowcount
